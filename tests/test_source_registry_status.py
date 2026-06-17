from __future__ import annotations

import json
from pathlib import Path

from scripts.source_registry_status import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_source_registry_splits_primary_support_model_and_market_sources(tmp_path: Path) -> None:
    source_json = tmp_path / "source.json"
    backfill_json = tmp_path / "backfill.json"
    hub_json = tmp_path / "hub.json"
    write_json(
        source_json,
        {
            "summary": {
                "runtime_cycle_status": "running",
                "runtime_age_min": 0.5,
            },
            "rows": [
                {
                    "icao": "KDAL",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 4,
                    "wu_age_min": 8,
                    "source_grade": "B",
                    "source_flags": "consensus_sparse_support|nowcast_conflict",
                    "issues": "nowcast_conflict_advisory",
                },
                {
                    "icao": "ZUUU",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 6,
                    "wu_age_min": None,
                    "source_grade": "C",
                    "source_flags": "taf_conflict|source_conflict",
                    "issues": "source_conflict|medium_source_grade_C",
                },
            ],
        },
    )
    write_json(
        hub_json,
        {
            "summary": {
                "status": "ok",
                "quote_rows": 120,
                "quote_city_count": 2,
                "open_child_markets": 22,
                "tokenized_child_markets": 24,
                "issues": [],
            }
        },
    )
    write_json(backfill_json, {"rows": []})

    payload = build_payload(source_json=source_json, source_backfill_json=backfill_json, hub_json=hub_json)
    by_source = {row["source"]: row for row in payload["rows"]}

    assert by_source["metar_noaa_spine"]["status"] == "ok"
    assert by_source["metar_noaa_spine"]["coverage_cities"] == 2
    assert by_source["weather_underground_wu"]["status"] == "advisory"
    assert by_source["forecast_model_stack"]["status"] == "advisory"
    assert by_source["source_consensus_grade"]["status"] == "blocked"
    assert "ZUUU" in by_source["source_consensus_grade"]["blockers"]
    assert by_source["polymarket_clob_quotes"]["status"] == "ok"
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_source_registry_blocks_missing_market_quotes(tmp_path: Path) -> None:
    source_json = tmp_path / "source.json"
    hub_json = tmp_path / "hub.json"
    write_json(
        source_json,
        {
            "summary": {"runtime_cycle_status": "success", "runtime_age_min": 1},
            "rows": [
                {
                    "icao": "KSEA",
                    "fastest_obs_source": "metar",
                    "fastest_obs_age_min": 5,
                    "source_grade": "B",
                    "source_flags": "",
                    "issues": "",
                }
            ],
        },
    )
    write_json(hub_json, {"summary": {"quote_rows": 0, "quote_city_count": 0, "open_child_markets": 0}})

    payload = build_payload(source_json=source_json, hub_json=hub_json)
    by_source = {row["source"]: row for row in payload["rows"]}

    assert by_source["polymarket_topology"]["status"] == "blocked"
    assert by_source["polymarket_clob_quotes"]["status"] == "blocked"
    assert payload["summary"]["market_quote_rows"] == 0


def test_source_registry_uses_passport_backfill_for_unknown_runtime_rows(tmp_path: Path) -> None:
    source_json = tmp_path / "source.json"
    backfill_json = tmp_path / "backfill.json"
    hub_json = tmp_path / "hub.json"
    write_json(
        source_json,
        {
            "summary": {"runtime_cycle_status": "warming_up", "runtime_age_min": 0.1},
            "rows": [{"icao": "KBKF", "fastest_obs_source": "unknown", "source_grade": "unknown", "status": "critical"}],
        },
    )
    write_json(
        backfill_json,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_grade": "B",
                    "source_status": "contract_ok",
                    "fastest_obs_source": "weather_underground_settlement",
                }
            ]
        },
    )
    write_json(hub_json, {"summary": {"quote_rows": 4, "quote_city_count": 1, "open_child_markets": 4, "tokenized_child_markets": 4}})

    payload = build_payload(source_json=source_json, source_backfill_json=backfill_json, hub_json=hub_json)

    assert payload["summary"]["source_grade_counts"] == {"B": 1}
    assert payload["summary"]["primary_fact_fastest_obs_counts"] == {"weather_underground_settlement": 1}
