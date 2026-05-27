from __future__ import annotations

import json
from pathlib import Path

from scripts.polymarket_connection_hub import build_payload, run_polymarket_connection_hub


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def topology_payload(generated_at_utc: str = "2026-05-27T18:00:00+00:00") -> dict:
    return {
        "generated_at_utc": generated_at_utc,
        "summary": {
            "validated_slugs": 1,
            "open_child_markets": 2,
            "tokenized_child_markets": 2,
            "visible_page_status": "ok",
        },
        "rows": [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "city_slug": "amsterdam",
                "local_date": "2026-05-27",
                "unit": "C",
                "event_slug": "highest-temperature-in-amsterdam-on-may-27-2026",
                "child_markets": [
                    {
                        "label": "21",
                        "slug": "amsterdam-21c",
                        "condition_id": "cond-21",
                        "yes_token_id": "yes-21",
                        "no_token_id": "no-21",
                        "yes_price": 0.9975,
                        "no_price": 0.0025,
                        "liquidity": 1000,
                        "volume": 2000,
                        "active": True,
                        "closed": False,
                        "accepting_orders": True,
                        "unit": "C",
                    },
                    {
                        "label": "22",
                        "slug": "amsterdam-22c",
                        "condition_id": "cond-22",
                        "yes_token_id": "yes-22",
                        "no_token_id": "no-22",
                        "yes_price": 0.003,
                        "no_price": 0.997,
                        "active": True,
                        "closed": False,
                        "accepting_orders": True,
                        "unit": "C",
                    },
                ],
            }
        ],
    }


def test_connection_hub_builds_quote_cache_and_ok_health(tmp_path: Path) -> None:
    topology_json = tmp_path / "topology.json"
    write_json(topology_json, topology_payload())

    payload = build_payload(
        topology_json=topology_json,
        generated_at_utc="2026-05-27T18:01:00+00:00",
        max_topology_age_sec=180,
    )

    assert payload["health"]["status"] == "ok"
    assert payload["health"]["open_child_markets"] == 2
    assert payload["health"]["quote_rows"] == 4
    keys = {row["quote_key"] for row in payload["rows"]}
    assert "EHAM|2026-05-27|YES|21" in keys
    assert "EHAM|2026-05-27|NO|22" in keys


def test_connection_hub_marks_empty_topology(tmp_path: Path) -> None:
    topology_json = tmp_path / "topology.json"
    write_json(topology_json, {"generated_at_utc": "2026-05-27T18:00:00+00:00", "rows": []})

    payload = build_payload(topology_json=topology_json, generated_at_utc="2026-05-27T18:01:00+00:00")

    assert payload["health"]["status"] == "empty"
    assert "quote_cache_empty" in payload["health"]["issues"]


def test_connection_hub_writes_reports_and_cache(tmp_path: Path) -> None:
    topology_json = tmp_path / "topology.json"
    output_json = tmp_path / "hub.json"
    output_md = tmp_path / "hub.md"
    output_csv = tmp_path / "hub.csv"
    quote_cache_json = tmp_path / "quote_cache.json"
    health_json = tmp_path / "health.json"
    write_json(topology_json, topology_payload())

    payload = run_polymarket_connection_hub(
        topology_json=topology_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        quote_cache_json=quote_cache_json,
        health_json=health_json,
    )

    assert payload["health"]["quote_rows"] == 4
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    assert quote_cache_json.exists()
    assert health_json.exists()
