from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_near_deal_alert_watcher import build_payload, format_card_message


def write_json(path: Path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def card(**kwargs):
    row = {
        "card_type": "post_peak_upper_NO_near_deal",
        "urgency": "near_miss",
        "city": "Paris",
        "icao": "LFPB",
        "local_date": "2026-05-24",
        "side": "NO",
        "bucket_c": 31,
        "price": 0.28,
        "score": 82,
        "missing": "price <= 0.22",
        "message": "Paris NO 31: осталось price <= 0.22",
        "polymarket_url": "https://polymarket.com/event/paris",
    }
    row.update(kwargs)
    return row


def test_alert_watcher_sends_new_near_deal_once(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(near_deal, {"rows": [card()]})

    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    second = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:01:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 1
    assert payload["summary"]["alerts_sent"] == 1
    assert second["summary"]["alerts_selected"] == 0
    assert len(sent) == 1
    assert "Почти сделка" in sent[0]
    assert "price &lt;= 0.22" in sent[0]


def test_alert_watcher_alerts_again_when_price_band_changes(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(near_deal, {"rows": [card(price=0.28)]})
    build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    write_json(near_deal, {"rows": [card(price=0.22)]})
    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T13:00:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 1
    assert payload["rows"][0]["price"] == 0.22
    assert len(sent) == 2


def test_alert_watcher_respects_max_alerts(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(
        near_deal,
        {
            "rows": [
                card(city="Paris", icao="LFPB", bucket_c=31),
                card(city="Madrid", icao="LEMD", bucket_c=33),
                card(city="Atlanta", icao="KATL", bucket_c=88),
            ]
        },
    )

    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        max_alerts=2,
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 2
    assert payload["summary"]["alerts_sent"] == 1
    assert len(sent) == 1
    assert "Atlanta" in sent[0]
    assert "Madrid" in sent[0]
    assert "Paris" not in sent[0]


def test_alert_watcher_digest_cooldown_suppresses_new_watch_burst(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(near_deal, {"rows": [card(city="Paris", icao="LFPB", bucket_c=31)]})
    build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    write_json(near_deal, {"rows": [card(city="Madrid", icao="LEMD", bucket_c=33)]})

    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:10:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 1
    assert payload["summary"]["alerts_sent"] == 0
    assert payload["rows"][0]["telegram_notification"]["status"] == "suppressed_digest_cooldown"
    assert len(sent) == 1


def test_alert_watcher_includes_printed_bucket_market_lag(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(
        near_deal,
        {
            "rows": [
                card(
                    card_type="printed_bucket_market_lag_watch",
                    side="YES",
                    bucket_c=30,
                    price=0.33,
                    missing="exit proof before live",
                    message="Milan printed bucket YES 30: осталось exit proof before live",
                )
            ]
        },
    )

    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 1
    assert payload["rows"][0]["card_type"] == "printed_bucket_market_lag_watch"
    assert len(sent) == 1


def test_alert_watcher_selects_nothing_when_disabled(tmp_path: Path) -> None:
    near_deal = tmp_path / "near_deal.json"
    state = tmp_path / "state.json"
    write_json(near_deal, {"rows": [card()]})

    payload = build_payload(
        input_json=near_deal,
        state_json=state,
        generated_at_utc="2026-05-24T12:00:00+00:00",
        alerts_enabled=False,
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["alerts_selected"] == 0
    assert payload["summary"]["alerts_sent"] == 0
    assert payload["rows"] == []


def test_format_card_message_escapes_html() -> None:
    message = format_card_message(card(city="<Paris>", missing="price <= 0.22"))

    assert "&lt;Paris&gt;" in message
    assert "price &lt;= 0.22" in message
