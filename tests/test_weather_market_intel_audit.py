from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_intel_audit import build_payload, discover_gamma_rows


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_discover_gamma_rows_finds_highest_and_lowest() -> None:
    def fetcher(url: str) -> str:
        if "lowest" in url:
            return json.dumps(
                [
                    {
                        "slug": "lowest-temperature-in-paris-on-may-29-2026",
                        "title": "Lowest temperature in Paris on May 29?",
                        "active": True,
                        "closed": False,
                        "markets": [
                            {
                                "active": True,
                                "closed": False,
                                "clobTokenIds": json.dumps(["yes", "no"]),
                            }
                        ],
                    }
                ]
            )
        return json.dumps(
            [
                {
                    "slug": "highest-temperature-in-houston-on-may-29-2026",
                    "title": "Highest temperature in Houston on May 29?",
                    "active": True,
                    "closed": False,
                    "markets": [
                        {
                            "active": True,
                            "closed": False,
                            "clobTokenIds": json.dumps(["yes", "no"]),
                        }
                    ],
                }
            ]
        )

    rows, errors = discover_gamma_rows(fetcher=fetcher)

    assert not errors
    assert {row["market_type"] for row in rows} == {"highest_temperature", "lowest_temperature"}
    assert {row["city_slug"] for row in rows} == {"houston", "paris"}
    assert all(row["open_child_markets"] == 1 for row in rows)


def test_build_payload_classifies_new_lowest_and_position_watch(tmp_path: Path, monkeypatch) -> None:
    topology_json = tmp_path / "topology.json"
    hub_json = tmp_path / "hub.json"
    positions_json = tmp_path / "positions.json"
    passport_json = tmp_path / "passport.json"
    write_json(
        topology_json,
        {
            "rows": [
                {
                    "event_slug": "highest-temperature-in-houston-on-may-29-2026",
                    "city_slug": "houston",
                    "icao": "KHOU",
                    "local_date": "2026-05-29",
                    "event_active": True,
                    "event_closed": False,
                    "open_child_market_count": 10,
                    "tokenized_child_market_count": 10,
                    "child_market_count": 10,
                    "topology_status": "child_market_open",
                }
            ]
        },
    )
    write_json(hub_json, {"summary": {"status": "ok", "quote_rows": 20, "open_child_markets": 10}})
    write_json(
        positions_json,
        {
            "positions": [
                {
                    "event_slug": "highest-temperature-in-dallas-on-may-22-2026",
                    "icao": "KDAL",
                    "side": "NO",
                    "token_id": "tok",
                    "shares": 5,
                    "current_value_usd": 0,
                    "attribution": "bot_live_order",
                }
            ]
        },
    )
    write_json(
        passport_json,
        {
            "rows": [
                {"icao": "KHOU", "readiness": "shadow_candidate"},
                {"icao": "KDAL", "readiness": "degraded_or_blocked"},
            ]
        },
    )
    monkeypatch.setattr(
        "scripts.weather_market_intel_audit.read_station_assignments",
        lambda: {
            "STATIONS": {
                "KHOU": {"polymarket_city": "houston"},
                "KDAL": {"polymarket_city": "dallas"},
            }
        },
    )

    def fetcher(url: str) -> str:
        return json.dumps(
            [
                {
                    "slug": "lowest-temperature-in-oslo-on-may-29-2026",
                    "title": "Lowest temperature in Oslo on May 29?",
                    "active": True,
                    "closed": False,
                    "markets": [
                        {
                            "active": True,
                            "closed": False,
                            "clobTokenIds": json.dumps(["yes", "no"]),
                        }
                    ],
                }
            ]
        )

    payload = build_payload(
        topology_json=topology_json,
        hub_json=hub_json,
        positions_json=positions_json,
        city_passport_json=passport_json,
        generated_at_utc="2026-05-29T00:00:00+00:00",
        fetcher=fetcher,
    )

    by_slug = {row["event_slug"]: row for row in payload["rows"]}
    assert by_slug["highest-temperature-in-houston-on-may-29-2026"]["recommendation"] == "watch_only_existing_dispatcher"
    assert by_slug["lowest-temperature-in-oslo-on-may-29-2026"]["recommendation"] == "watch_only_new_market_type"
    assert by_slug["highest-temperature-in-dallas-on-may-22-2026"]["recommendation"] == "position_watch_data_api"
    assert payload["summary"]["lowest_temperature_rows"] == 1
    assert payload["summary"]["data_api_position_rows"] == 1
