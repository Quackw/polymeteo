from __future__ import annotations

import json
from pathlib import Path

from scripts.city_strategy_assignment_worklist import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_assignment_prefers_paper_first_evidence(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    promotion = tmp_path / "promotion.json"
    money = tmp_path / "money.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {"rows": [{"icao": "RKSI", "city": "Seoul", "rating": "C", "profile": "Asia settlement-airport", "thermal_phase": "past_peak", "router_strategy": "none"}]},
    )
    write_json(money, {"rows": [{"icao": "RKSI", "money_status": "paper_live_rehearsal", "money_score": 70}]})
    write_json(
        promotion,
        {
            "rows": [
                {"icao": "RKSI", "strategy": "pre_peak_stall_upper_NO", "promotion_bucket": "paper_first_candidate", "helicopters": 3},
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "promotion_bucket": "watch_priority", "helicopters": 1},
            ]
        },
    )

    payload = build_payload(passport_json=passport, money_json=money, promotion_json=promotion, pre_json=e, queue_json=e)
    row = payload["rows"][0]
    assert row["suggested_strategy"] == "pre_peak_stall_upper_NO"
    assert row["assignment_confidence"] == "high"
    assert "RKSI" in payload["summary"]["high_confidence_icaos"]


def test_assignment_uses_profile_default_when_no_evidence(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {"rows": [{"icao": "KATL", "city": "Atlanta", "rating": "C", "profile": "US/Fahrenheit airport", "thermal_phase": "morning_build", "router_strategy": "none"}]},
    )

    payload = build_payload(passport_json=passport, money_json=e, promotion_json=e, pre_json=e, queue_json=e)
    row = payload["rows"][0]
    assert row["suggested_strategy"] == "post_peak_upper_NO"
    assert row["assignment_confidence"] == "low"


def test_assignment_ignores_already_routed_city(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {"rows": [{"icao": "KLGA", "city": "New York", "rating": "B", "profile": "US/Fahrenheit airport", "thermal_phase": "past_peak", "router_strategy": "post_peak_upper_NO"}]},
    )

    payload = build_payload(passport_json=passport, money_json=e, promotion_json=e, pre_json=e, queue_json=e)
    assert payload["rows"] == []


def test_assignment_retains_watch_strategy_fallback(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "rating": "C",
                    "profile": "US/Fahrenheit airport",
                    "thermal_phase": "morning_build",
                    "router_strategy": "pre_peak_stall_upper_NO",
                    "router_permission": "watch_strategy",
                    "strategy_assignment_confidence": "high",
                }
            ]
        },
    )

    payload = build_payload(passport_json=passport, money_json=e, promotion_json=e, pre_json=e, queue_json=e)
    assert payload["rows"][0]["icao"] == "KMIA"
    assert payload["rows"][0]["suggested_strategy"] == "pre_peak_stall_upper_NO"


def test_assignment_covers_d_city_as_blocked_watch(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        passport,
        {"rows": [{"icao": "OPKC", "city": "Karachi", "rating": "D", "profile": "generic", "thermal_phase": "past_peak", "router_strategy": "none"}]},
    )

    payload = build_payload(passport_json=passport, money_json=e, promotion_json=e, pre_json=e, queue_json=e)
    assert payload["rows"][0]["suggested_strategy"] == "post_peak_upper_NO"
    assert payload["rows"][0]["assignment_confidence"] == "low"
