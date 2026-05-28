from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_bucket_flip_watch import build_payload, run_thermal_core_bucket_flip_watch


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def runtime_payload(*, regime: str = "peak_locked") -> dict:
    return {
        "cities": [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "day_max": 21.0,
                "parallel_consensus_regime": regime,
                "parallel_consensus_quality_flag": "locked_actual" if regime == "peak_locked" else "",
                "alignment_metrics": {"local_date": "2026-05-27", "primary_regime": "post_peak_lock"},
                "model_spread_c": 1.6,
                "source_quality_grade": "B",
            }
        ]
    }


def topology_payload(*, printed_yes: float, upper_yes: float) -> dict:
    return {
        "rows": [
            {
                "icao": "EHAM",
                "city": "Amsterdam",
                "local_date": "2026-05-27",
                "unit": "C",
                "child_markets": [
                    {"label": "20", "yes_price": 0.02, "no_price": 0.98, "slug": "amsterdam-20c"},
                    {"label": "21", "yes_price": printed_yes, "no_price": 1.0 - printed_yes, "slug": "amsterdam-21c"},
                    {"label": "22", "yes_price": upper_yes, "no_price": 1.0 - upper_yes, "slug": "amsterdam-22c"},
                ],
            }
        ]
    }


def test_bucket_flip_watch_marks_completed_amsterdam_flip(tmp_path: Path) -> None:
    runtime_json = tmp_path / "signals.json"
    topology_json = tmp_path / "topology.json"
    write_json(runtime_json, runtime_payload())
    write_json(topology_json, topology_payload(printed_yes=0.9975, upper_yes=0.003))

    payload = build_payload(
        runtime_json=runtime_json,
        topology_json=topology_json,
        generated_at_utc="2026-05-27T18:30:00+00:00",
    )

    assert payload["summary"]["completed_flip_learn_rows"] == 1
    assert payload["summary"]["actionable_watch_rows"] == 0
    assert payload["rows"][0]["action"] == "completed_bucket_flip_learn"
    assert payload["rows"][0]["actual_market_bucket"] == 21


def test_bucket_flip_watch_finds_printed_and_upper_entry_windows(tmp_path: Path) -> None:
    runtime_json = tmp_path / "signals.json"
    topology_json = tmp_path / "topology.json"
    write_json(runtime_json, runtime_payload())
    write_json(topology_json, topology_payload(printed_yes=0.45, upper_yes=0.30))

    payload = build_payload(
        runtime_json=runtime_json,
        topology_json=topology_json,
        generated_at_utc="2026-05-27T16:15:00+00:00",
    )

    actions = {row["action"] for row in payload["rows"]}
    assert actions == {"printed_bucket_yes_entry_watch", "upper_bucket_no_entry_watch"}
    assert payload["summary"]["actionable_watch_rows"] == 2
    assert payload["summary"]["by_region"] == {"Europe": 2}


def test_bucket_flip_watch_prefers_connection_hub_quote_cache(tmp_path: Path) -> None:
    runtime_json = tmp_path / "signals.json"
    topology_json = tmp_path / "topology.json"
    quote_cache_json = tmp_path / "quote_cache.json"
    write_json(runtime_json, runtime_payload())
    write_json(topology_json, {"rows": []})
    write_json(
        quote_cache_json,
        {
            "rows": [
                {
                    "quote_source": "polymarket_connection_hub",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-27",
                    "side": "YES",
                    "bucket_c": 21,
                    "bucket_label": "21",
                    "market_unit": "C",
                    "price": 0.45,
                    "yes_price": 0.45,
                    "no_price": 0.55,
                    "market_slug": "amsterdam-21c",
                },
                {
                    "quote_source": "polymarket_connection_hub",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-27",
                    "side": "NO",
                    "bucket_c": 21,
                    "bucket_label": "21",
                    "market_unit": "C",
                    "price": 0.55,
                    "yes_price": 0.45,
                    "no_price": 0.55,
                    "market_slug": "amsterdam-21c",
                },
                {
                    "quote_source": "polymarket_connection_hub",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-27",
                    "side": "YES",
                    "bucket_c": 22,
                    "bucket_label": "22",
                    "market_unit": "C",
                    "price": 0.30,
                    "yes_price": 0.30,
                    "no_price": 0.70,
                    "market_slug": "amsterdam-22c",
                },
                {
                    "quote_source": "polymarket_connection_hub",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-27",
                    "side": "NO",
                    "bucket_c": 22,
                    "bucket_label": "22",
                    "market_unit": "C",
                    "price": 0.70,
                    "yes_price": 0.30,
                    "no_price": 0.70,
                    "market_slug": "amsterdam-22c",
                },
            ]
        },
    )

    payload = build_payload(
        runtime_json=runtime_json,
        topology_json=topology_json,
        connection_quote_cache_json=quote_cache_json,
        generated_at_utc="2026-05-27T16:15:00+00:00",
    )

    assert payload["quote_source"] == "polymarket_connection_quote_cache"
    assert {row["action"] for row in payload["rows"]} == {
        "printed_bucket_yes_entry_watch",
        "upper_bucket_no_entry_watch",
    }


def test_bucket_flip_watch_ignores_unlocked_runtime(tmp_path: Path) -> None:
    runtime_json = tmp_path / "signals.json"
    topology_json = tmp_path / "topology.json"
    payload = runtime_payload(regime="warming")
    payload["cities"][0]["alignment_metrics"] = {"local_date": "2026-05-27", "primary_regime": "warming"}
    write_json(runtime_json, payload)
    write_json(topology_json, topology_payload(printed_yes=0.45, upper_yes=0.30))

    result = build_payload(runtime_json=runtime_json, topology_json=topology_json)

    assert result["summary"]["rows"] == 0


def test_bucket_flip_watch_writes_reports(tmp_path: Path) -> None:
    runtime_json = tmp_path / "signals.json"
    topology_json = tmp_path / "topology.json"
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"
    output_csv = tmp_path / "out.csv"
    write_json(runtime_json, runtime_payload())
    write_json(topology_json, topology_payload(printed_yes=0.9975, upper_yes=0.003))

    payload = run_thermal_core_bucket_flip_watch(
        runtime_json=runtime_json,
        topology_json=topology_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["rows"] == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
