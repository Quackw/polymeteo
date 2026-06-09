import json

from scripts import send_weather_brain_test_signal as script


def test_test_signal_is_dry_run_by_default(monkeypatch, capsys) -> None:
    def fail_send(message: str) -> dict:
        raise AssertionError("send_notification should not be called in dry-run mode")

    monkeypatch.setattr(script.watcher, "send_notification", fail_send)

    assert script.main([]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["would_send"] is True
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert "No orders. No live." in payload["message"]


def test_test_signal_send_requires_explicit_flag(monkeypatch, capsys) -> None:
    sent_messages: list[str] = []

    def fake_send(message: str) -> dict:
        sent_messages.append(message)
        return {"sent": 1}

    monkeypatch.setattr(script.watcher, "send_notification", fake_send)

    assert script.main(["--send"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is False
    assert payload["sent"] == 1
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert len(sent_messages) == 1
