from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_strategy_router import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(**kwargs) -> dict:
    payload = {
        "icao": "EHAM",
        "city": "Amsterdam",
        "local_date": "2026-05-28",
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 23.0,
        "fresh_price": 0.06,
        "priority_score": 80,
        "thermal_core_class": "post_peak_stall",
        "thermal_core_review_eligible": True,
        "thermal_core_corridor_decision": "block",
        "thermal_core_corridor_blockers": ["review_verdict_not_operator_review:shadow_only"],
        "thermal_core_corridor_score": 42,
        "thermal_core_corridor_price": 0.06,
    }
    payload.update(kwargs)
    return payload


def test_router_prefers_live_candidate_over_shadow(tmp_path: Path) -> None:
    quote_json = tmp_path / "quote.json"
    corridor_json = tmp_path / "corridor.json"
    write_json(quote_json, {"rows": []})
    write_json(
        corridor_json,
        {
            "rows": [
                row(thermal_core_label="printed_bucket_market_lag", side="YES", thermal_core_corridor_decision="pass_shadow_corridor"),
                row(bucket_c=24, thermal_core_corridor_decision="pass_live_corridor", thermal_core_corridor_blockers=[]),
            ]
        },
    )

    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json, generated_at_utc="2026-05-28T00:00:00Z")

    assert payload["summary"]["live_candidates"] == 1
    assert payload["rows"][0]["selected_strategy"] == "post_peak_upper_NO"
    assert payload["rows"][0]["permission"] == "live_candidate"


def test_router_prefers_shadow_to_blocked(tmp_path: Path) -> None:
    quote_json = tmp_path / "quote.json"
    corridor_json = tmp_path / "corridor.json"
    write_json(
        quote_json,
        {
            "rows": [
                row(
                    thermal_core_label="post_peak_upper_NO",
                    thermal_core_corridor_decision=None,
                    thermal_core_corridor_blockers=[],
                    thermal_core_review_eligible=False,
                    priority_score=95,
                )
            ]
        },
    )
    write_json(
        corridor_json,
        {
            "rows": [
                row(thermal_core_label="yes_ladder_hot", side="YES", thermal_core_corridor_decision="pass_shadow_corridor")
            ]
        },
    )

    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json)

    selected = payload["rows"][0]
    assert selected["selected_strategy"] == "yes_ladder_hot"
    assert selected["permission"] == "shadow"
    assert selected["alternatives"][0]["strategy"] == "post_peak_upper_NO"


def test_router_groups_multiple_cities(tmp_path: Path) -> None:
    quote_json = tmp_path / "quote.json"
    corridor_json = tmp_path / "corridor.json"
    write_json(quote_json, {"rows": [row(icao="EHAM"), row(icao="KSEA", city="Seattle", thermal_core_label="confirmed_bucket_lag", side="YES")]})
    write_json(corridor_json, {"rows": []})

    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json)

    assert payload["summary"]["cities"] == 2
    assert {item["icao"] for item in payload["rows"]} == {"EHAM", "KSEA"}
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_router_attaches_soft_herbie_confirmation_without_blocking(tmp_path: Path) -> None:
    quote_json = tmp_path / "quote.json"
    corridor_json = tmp_path / "corridor.json"
    herbie_json = tmp_path / "herbie.json"
    write_json(quote_json, {"rows": []})
    write_json(
        corridor_json,
        {
            "rows": [
                row(
                    thermal_core_corridor_decision="pass_live_corridor",
                    thermal_core_corridor_blockers=[],
                    bucket_c=23.0,
                    side="NO",
                    fresh_price=0.06,
                )
            ]
        },
    )
    write_json(
        herbie_json,
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "local_date": "2026-05-28",
                    "bucket_c": 23.0,
                    "market_probability": 0.06,
                    "action": "NO_candidate_shadow",
                    "severity": "medium",
                    "risk_score": 7,
                    "short_reason": "Herbie agrees upper bucket is overpriced",
                }
            ]
        },
    )

    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json, herbie_risk_json=herbie_json)

    selected = payload["rows"][0]
    assert selected["permission"] == "live_candidate"
    assert selected["herbie_status"] == "herbie_confirms"
    assert selected["herbie_hard_block"] is False
    assert selected["herbie_score_adjustment"] > 0


def test_router_missing_herbie_is_non_blocking_no_confirmation(tmp_path: Path) -> None:
    quote_json = tmp_path / "quote.json"
    corridor_json = tmp_path / "corridor.json"
    herbie_json = tmp_path / "missing.json"
    write_json(quote_json, {"rows": []})
    write_json(
        corridor_json,
        {
            "rows": [
                row(
                    thermal_core_corridor_decision="pass_live_corridor",
                    thermal_core_corridor_blockers=[],
                    bucket_c=23.0,
                    side="NO",
                )
            ]
        },
    )

    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json, herbie_risk_json=herbie_json)

    selected = payload["rows"][0]
    assert selected["permission"] == "live_candidate"
    assert selected["herbie_status"] == "no_herbie_confirmation"
    assert selected["herbie_hard_block"] is False
    assert selected["herbie_score_adjustment"] == 0.0
