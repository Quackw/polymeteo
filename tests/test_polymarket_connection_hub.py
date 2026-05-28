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
    last_good_quote_cache_json = tmp_path / "quote_cache.last_good.json"
    health_json = tmp_path / "health.json"
    write_json(topology_json, topology_payload())

    payload = run_polymarket_connection_hub(
        topology_json=topology_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        quote_cache_json=quote_cache_json,
        last_good_quote_cache_json=last_good_quote_cache_json,
        health_json=health_json,
    )

    assert payload["health"]["quote_rows"] == 4
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    assert quote_cache_json.exists()
    assert last_good_quote_cache_json.exists()
    assert health_json.exists()


def test_connection_hub_preserves_last_good_cache_on_empty_refresh(tmp_path: Path) -> None:
    topology_json = tmp_path / "topology.json"
    output_json = tmp_path / "hub.json"
    output_md = tmp_path / "hub.md"
    output_csv = tmp_path / "hub.csv"
    quote_cache_json = tmp_path / "quote_cache.json"
    last_good_quote_cache_json = tmp_path / "quote_cache.last_good.json"
    health_json = tmp_path / "health.json"
    write_json(topology_json, topology_payload())
    good_payload = run_polymarket_connection_hub(
        topology_json=topology_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        quote_cache_json=quote_cache_json,
        last_good_quote_cache_json=last_good_quote_cache_json,
        health_json=health_json,
    )
    write_json(
        topology_json,
        {
            "generated_at_utc": "2026-05-27T18:05:00+00:00",
            "summary": {
                "open_child_markets": 0,
                "tokenized_child_markets": 0,
                "listing_discovery_failed": True,
                "visible_page_status": "fetch_failed",
            },
            "rows": [],
        },
    )

    guarded_payload = run_polymarket_connection_hub(
        topology_json=topology_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        quote_cache_json=quote_cache_json,
        last_good_quote_cache_json=last_good_quote_cache_json,
        health_json=health_json,
    )

    written_cache = json.loads(quote_cache_json.read_text(encoding="utf-8"))
    assert guarded_payload["health"]["status"] == "degraded"
    assert guarded_payload["health"]["last_good_cache_used"] is True
    assert guarded_payload["health"]["quote_rows"] == good_payload["health"]["quote_rows"]
    assert len(written_cache["rows"]) == good_payload["health"]["quote_rows"]
    assert "using_last_good_quote_cache" in guarded_payload["health"]["issues"]


def test_connection_hub_marks_last_good_topology_degraded(tmp_path: Path) -> None:
    topology = tmp_path / "topology.json"
    topology.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-20T12:00:00+00:00",
                "summary": {
                    "open_child_markets": 1,
                    "tokenized_child_markets": 1,
                    "validated_slugs": 1,
                    "topology_last_good_used": True,
                    "topology_last_good_generated_at_utc": "2026-05-20T11:59:00+00:00",
                },
                "rows": [
                    {
                        "icao": "EGLC",
                        "city": "London",
                        "city_slug": "london",
                        "local_date": "2026-05-20",
                        "slug": "highest-temperature-in-london-on-may-20-2026",
                        "event_slug": "highest-temperature-in-london-on-may-20-2026",
                        "unit": "C",
                        "child_markets": [
                            {
                                "label": "18°C",
                                "slug": "london-18c",
                                "condition_id": "condition-123",
                                "yes_price": 0.4,
                                "no_price": 0.6,
                                "yes_token_id": "yes-token",
                                "no_token_id": "no-token",
                                "unit": "C",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = run_polymarket_connection_hub(
        topology_json=topology,
        output_json=tmp_path / "hub.json",
        output_md=tmp_path / "hub.md",
        output_csv=tmp_path / "hub.csv",
        quote_cache_json=tmp_path / "quote_cache.json",
        last_good_quote_cache_json=tmp_path / "quote_cache.last_good.json",
        health_json=tmp_path / "health.json",
    )

    assert payload["health"]["status"] == "degraded"
    assert payload["health"]["quote_rows"] == 2
    assert payload["health"]["topology_last_good_used"] is True
    assert "using_last_good_topology" in payload["health"]["issues"]
