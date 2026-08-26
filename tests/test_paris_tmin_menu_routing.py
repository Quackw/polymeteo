from __future__ import annotations

from core.bot_route_maps import reply_button_action


def test_paris_night_reply_button_routes_to_parnight() -> None:
    assert reply_button_action("🌙 Ночь Париж") == "parnight"


def test_paris_night_english_reply_button_alias() -> None:
    assert reply_button_action("🌙 Paris Night") == "parnight"


def test_morning_brief_reply_button_routes_to_one_card() -> None:
    assert reply_button_action("🌅 Брифинг") == "morning_brief"


def test_trading_windows_reply_button_routes_to_schedule_card() -> None:
    assert reply_button_action("⏱ Окна") == "trading_windows"
