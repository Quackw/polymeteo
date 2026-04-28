from __future__ import annotations

from bot_route_maps import reply_button_action


def test_paris_night_reply_button_routes_to_parnight() -> None:
    assert reply_button_action("🌙 Ночь Париж") == "parnight"


def test_paris_night_english_reply_button_alias() -> None:
    assert reply_button_action("🌙 Paris Night") == "parnight"
