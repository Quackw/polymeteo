import json
from pathlib import Path

from scripts import weather_brain_pre_flip_telegram_watcher as watcher


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def alert_row(**overrides: object) -> dict:
    row = {
        "icao": "KORD",
        "city": "Chicago",
        "local_date": "2026-06-04",
        "alert_status": "pre_flip_watch",
        "alert_score": 72,
        "primary_bucket": 81,
        "candidate_next_bucket": 82,
        "distance_to_next_bucket": 0.4,
        "warm_rate_60m_c_h": 1.2,
        "heating_path": "accelerating",
        "weather_trust_verdict": "supports_early_heating_path",
        "support_reasons": ["next_runner:82", "distance_to_next:0.40"],
        "what_would_cancel": ["temperature stalls for 30m", "runner bucket stops being next_threshold"],
        "market_comparison": {
            "market_compare_status": "market_watching_candidate",
            "candidate_market_yes_price": 0.42,
            "candidate_market_no_price": 0.58,
            "candidate_core_probability": 0.27,
            "market_event_url": "https://polymarket.com/event/chicago-test",
        },
        "entry_timing_state": "entry_window",
        "telegram_alert_candidate": True,
        "strategy_core_gate": "strategy_core_ready",
        "strategy_core_reasons": ["strategy_gate:weather_brain_runner_supported", "core_probability:0.380"],
        "strategy_core_blockers": [],
        "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
        "strategy_alignment": {
            "strategy": "printed_bucket_market_lag_v2",
            "weather_brain_gate": "weather_brain_runner_supported",
            "strategy_bucket": 82,
            "side": "YES",
        },
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "alert_signature": "2026-06-04|KORD|81|82|pre_flip_watch",
    }
    row.update(overrides)
    return row


def test_pre_flip_watcher_defaults_to_disabled(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [alert_row()]})

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )

    assert payload["summary"]["alerts_enabled"] is False
    assert payload["summary"]["alerts_selected"] == 0
    assert "telegram_ready" in payload["summary"]
    assert "telegram_outbound_enabled" in payload["summary"]
    assert "telegram_credential_status" in payload


def test_pre_flip_watcher_respects_closed_telegram_outbound_gate(tmp_path: Path, monkeypatch) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [alert_row()]})
    monkeypatch.setenv("POLYMETEO_WEATHER_BRAIN_PREFLIP_TG_ALERTS_ENABLED", "true")
    monkeypatch.setattr(watcher, "project_alerts_enabled", lambda: True)
    monkeypatch.setattr(watcher, "telegram_outbound_enabled", lambda: False)

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )

    assert payload["summary"]["alert_candidates"] == 1
    assert payload["summary"]["project_alerts_gate_enabled"] is True
    assert payload["summary"]["telegram_outbound_enabled"] is False
    assert payload["summary"]["alerts_enabled"] is False
    assert payload["summary"]["alerts_selected"] == 0
    assert payload["summary"]["alerts_failed"] == 0


def test_pre_flip_watcher_sends_and_dedupes_with_fake_notifier(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [alert_row()]})
    calls = []

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 1
    assert payload["summary"]["alerts_sent"] == 1
    assert "Стратегический погодный сигнал" in calls[0]
    assert "Модель" in calls[0]
    assert "Голова" not in calls[0]
    assert "Рынок" in calls[0]
    assert "Да <b>0.420</b>" in calls[0]
    assert "Вероятность исполнения: <b>27.0%</b>" in calls[0]
    assert "Голова даёт" not in calls[0]
    assert "Сценарий" in calls[0]
    assert "📍 Сейчас" in calls[0]
    assert "🟢 активен" in calls[0]
    assert "модель, стратегия и ядро согласны" in calls[0]
    assert "будет переворот" in calls[0]
    assert "стратегия смотрит в соседний диапазон модели" in calls[0]
    assert "printed_bucket_market_lag_v2" not in calls[0]
    assert "модель видит соседний бакет 82" in calls[0]
    assert "вероятность исполнения достаточная" in calls[0]
    assert "стратегия подтверждает сценарий" in calls[0]
    assert "Модель следит" in calls[0]
    assert "Отмена, если" not in calls[0]
    assert "соседний бакет пропал" in calls[0]
    assert "вероятность исполнения упала ниже порога" in calls[0]
    assert "без ордеров" in calls[0]

    second = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:05:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert second["summary"]["alerts_selected"] == 0
    assert len(calls) == 1


def test_pre_flip_watcher_formats_bucket_hold_card_in_human_language(tmp_path: Path) -> None:
    message = watcher.format_message(
        alert_row(
            alert_status="bucket_hold_strong",
            alert_score=84,
            primary_bucket=20,
            candidate_next_bucket=20,
            entry_timing_state="late_hold",
            heating_path="peak_locked",
            support_reasons=[
                "primary_bucket:20",
                "brain_bucket_hold_market_catchup",
                "temperature_trace_supports_primary",
                "primary_probability:0.580",
                "runner_gap:0.380",
            ],
            market_comparison={
                "market_compare_status": "market_watching_candidate",
                "candidate_market_yes_price": 0.31,
                "candidate_market_no_price": 0.69,
                "candidate_core_probability": 0.58,
            },
            strategy_alignment={
                "strategy": "printed_bucket_market_lag_v2",
                "weather_brain_gate": "weather_brain_bucket_hold_supported",
                "strategy_bucket": 20,
                "side": "YES",
            },
            strategy_core_reasons=["strategy_gate:weather_brain_bucket_hold_supported", "core_probability:0.580"],
            signal_state={"status": "weakened", "reasons": ["market_recent_lift_watch"]},
        )
    )

    assert "этот бакет закрепляется" in message
    assert "Бакет дня: <b>20</b> держится" in message
    assert "Сейчас: <b>20</b> → закрепляется: <b>20</b>" not in message
    assert "день уже на максимуме" in message
    assert "До след. границы" in message
    assert "стратегия смотрит в закрепляющийся диапазон модели" in message
    assert "позднее удержание бакета, не свежий вход" in message
    assert "модель считает: этот бакет закрепляется сейчас" in message
    assert "температура подтверждает бакет 20" in message
    assert "модель даёт бакету 58.0%" in message
    assert "соседние бакеты слабее: разрыв 38.0%" in message
    assert "🟡 ослаб" in message
    assert "рынок уже быстро поднялся" in message
    assert "Модель следит" in message
    assert "модель перестала держать этот бакет" in message
    assert "температура обновила максимум выше" not in message
    assert "будет переворот" not in message


def test_pre_flip_watcher_uses_plain_late_phase_weather_label(tmp_path: Path) -> None:
    message = watcher.format_message(
        alert_row(
            alert_status="bucket_hold_strong",
            primary_bucket=32,
            candidate_next_bucket=32,
            entry_timing_state="late_hold",
            heating_path="peak_locked",
            weather_trust_verdict="late_weather_context_only",
        )
    )

    assert "день уже в поздней фазе" in message
    assert "поздний контекст" not in message


def test_pre_flip_watcher_does_not_send_weather_only_watch(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(
        input_p,
        {
            "rows": [
                alert_row(
                    strategy_core_gate="weather_only_watch",
                    telegram_alert_candidate=False,
                    strategy_core_blockers=["no_strategy_bucket_alignment"],
                )
            ]
        },
    )
    calls = []

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert payload["summary"]["alert_candidates"] == 0
    assert payload["summary"]["alerts_selected"] == 0
    assert calls == []


def test_pre_flip_watcher_does_not_send_late_hold_even_if_candidate_flag_is_true(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(
        input_p,
        {
            "rows": [
                alert_row(
                    alert_status="bucket_hold_strong",
                    entry_timing_state="late_hold",
                    telegram_alert_candidate=True,
                )
            ]
        },
    )

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["alert_candidates"] == 0
    assert payload["summary"]["alerts_selected"] == 0


def test_pre_flip_watcher_reports_injected_notifier_ready(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [alert_row()]})

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["telegram_ready"] is True
    assert payload["summary"]["telegram_route"] == "injected_notifier"
    assert payload["summary"]["telegram_outbound_enabled"] is True
    assert payload["summary"]["telegram_missing_credentials"] == []


def test_pre_flip_watcher_does_not_send_entry_window_watch_gate(tmp_path: Path) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(
        input_p,
        {
            "rows": [
                alert_row(
                    strategy_core_gate="strategy_entry_window_watch",
                    strategy_core_reasons=["entry_window_strategy:printed_bucket_market_lag_v2"],
                )
            ]
        },
    )
    calls = []

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert payload["summary"]["alert_candidates"] == 0
    assert payload["summary"]["alerts_sent"] == 0
    assert calls == []


def test_pre_flip_watcher_reports_extra_chat_ids(tmp_path: Path, monkeypatch) -> None:
    input_p = tmp_path / "preflip.json"
    state_p = tmp_path / "state.json"
    write_json(input_p, {"rows": [alert_row()]})
    monkeypatch.setenv("POLYMETEO_WEATHER_BRAIN_PREFLIP_EXTRA_CHAT_IDS", "123456789,987654321")
    monkeypatch.setattr(watcher, "load_started_chat_ids", lambda path=watcher.CHAT_IDS_JSON: ["111111", "222222"])

    payload = watcher.build_payload(
        input_json=input_p,
        state_json=state_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
        alerts_enabled=True,
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["telegram_extra_chat_ids"] == []
    assert payload["summary"]["telegram_started_chat_ids"] == ["1…1", "2…2"]

    status = watcher.telegram_credential_status()
    assert status["extra_chat_ids"] == ["1234…6789", "9876…4321"]
    assert status["started_chat_ids"] == ["1…1", "2…2"]


def test_broadcast_chat_ids_merges_started_and_explicit_without_duplicates(monkeypatch) -> None:
    monkeypatch.setenv("POLYMETEO_WEATHER_BRAIN_PREFLIP_EXTRA_CHAT_IDS", "100,200,300")
    monkeypatch.setattr(watcher, "load_started_chat_ids", lambda path=watcher.CHAT_IDS_JSON: ["200", "400", "500"])

    broadcast = watcher.broadcast_chat_ids(primary_chat_id="100")

    assert broadcast == ["200", "300", "400", "500"]
