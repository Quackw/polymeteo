from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_paper_telegram_watcher as watcher


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def signal_row(**overrides: object) -> dict:
    row = {
        "strict_paper_signal_candidate": True,
        "telegram_policy": "operator_watch_only",
        "signal_signature": "2026-06-08|NZWN|confirmed_bucket_lag|YES|16|0.17",
        "icao": "NZWN",
        "city": "Wellington 🇳🇿",
        "local_date": "2026-06-08",
        "strategy": "confirmed_bucket_lag",
        "side": "YES",
        "strategy_bucket": 16,
        "entry_price": 0.17,
        "weather_brain_gate": "weather_brain_runner_supported",
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, rows: list[dict], *, calls: list[str]) -> dict:
    input_p = tmp_path / "signals.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": rows})
    return watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-08T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )


def test_strict_paper_watcher_sends_operator_watch_with_city_and_no_orders(tmp_path: Path) -> None:
    calls: list[str] = []
    payload = build(tmp_path, [signal_row()], calls=calls)

    assert payload["summary"]["alert_candidates"] == 1
    assert payload["summary"]["alerts_sent"] == 1
    assert payload["generated_at"] == payload["generated_at_utc"]
    assert payload["selected"] == payload["summary"]["alerts_selected"] == 1
    assert payload["summary"]["selected"] == payload["summary"]["alerts_selected"] == 1
    assert payload["sent"] == payload["summary"]["alerts_sent"] == 1
    assert payload["summary"]["sent"] == payload["summary"]["alerts_sent"] == 1
    assert payload["failed"] == payload["summary"]["alerts_failed"] == 0
    assert payload["summary"]["failed"] == payload["summary"]["alerts_failed"] == 0
    assert payload["notified_signatures"] == payload["summary"]["notified_signatures"] == 1
    assert payload["route_mode"] == payload["summary"]["telegram_route"]
    assert payload["route_mode"] == payload["summary"]["route"]
    assert payload["outbound_enabled"] is True
    assert payload["summary"]["telegram_outbound_enabled"] is True
    assert payload["summary"]["outbound_enabled"] is True
    assert "Strict paper watch signal" in calls[0]
    assert "Город: <b>Wellington 🇳🇿</b>" in calls[0]
    assert "ICAO: <code>NZWN</code>" in calls[0]
    assert "paper-only / operator review" in calls[0]
    assert "Live: <b>OFF</b>" in calls[0]
    assert "Orders: <b>0</b>" in calls[0]
    assert "не приказ на вход" in calls[0]


def test_strict_paper_watcher_dedupes_signatures(tmp_path: Path) -> None:
    calls: list[str] = []
    input_p = tmp_path / "signals.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [signal_row()]})

    first = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-08T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )
    second = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-08T12:05:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert first["summary"]["alerts_selected"] == 1
    assert second["summary"]["alerts_selected"] == 0
    assert len(calls) == 1


def test_strict_paper_watcher_does_not_send_soft_or_live_rows(tmp_path: Path) -> None:
    calls: list[str] = []
    payload = build(
        tmp_path,
        [
            signal_row(strict_paper_signal_candidate=False),
            signal_row(signal_signature="live", live_flags_changed=True),
            signal_row(signal_signature="orders", real_orders_sent=1),
        ],
        calls=calls,
    )

    assert payload["summary"]["alert_candidates"] == 0
    assert payload["summary"]["alerts_selected"] == 0
    assert calls == []


def test_partial_fanout_with_primary_ok_counts_as_sent_and_dedupes(tmp_path: Path) -> None:
    input_p = tmp_path / "signals.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [signal_row()]})

    calls: list[str] = []
    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-08T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True, "primary_ok": True, "status": "partial_or_failed"},
    )
    second = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-08T12:05:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_sent"] == 1
    assert payload["summary"]["alerts_failed"] == 0
    assert second["summary"]["alerts_selected"] == 0
    assert len(calls) == 1
