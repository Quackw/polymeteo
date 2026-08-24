from __future__ import annotations

import json
from pathlib import Path

from scripts.validate_market_control_cases import validate


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "docs" / "control_cases" / "market_screenshot_cases.json"


def test_control_case_registry_is_complete_and_valid() -> None:
    payload = json.loads(REGISTRY.read_text())
    assert validate(payload) == []
    cities = {row["city"] for row in payload["cases"]}
    assert {"Анкара", "Москва", "Торонто", "Чэнду", "Тайбэй", "Куала-Лумпур", "Хельсинки", "Стамбул", "Денвер", "Амстердам", "Циндао", "Шэньчжэнь", "Токио", "Варшава", "Веллингтон", "Лакхнау"} <= cities


def test_graph_price_is_not_marked_as_official_resolution() -> None:
    payload = json.loads(REGISTRY.read_text())
    for case in payload["cases"]:
        outcome = case["outcome"]
        assert outcome["official_status"] in {
            "pending",
            "awaiting_official_resolution",
            "proposed_not_closed",
            "verified",
        }
