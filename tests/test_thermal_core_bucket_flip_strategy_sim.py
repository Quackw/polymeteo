from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_bucket_flip_exit_monitor import build_payload as build_exit_payload
from scripts.thermal_core_bucket_flip_strategy_simulator import build_payload as build_sim_payload


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_bucket_flip_strategy_simulator_appends_yes_and_no_plans(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "printed_bucket_yes_entry_watch",
                    "icao": "RJTT",
                    "city": "Tokyo",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.30,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.25,
                    "upper_no": 0.75,
                },
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "RJTT",
                    "city": "Tokyo",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.30,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.25,
                    "upper_no": 0.75,
                },
            ]
        },
    )

    payload = build_sim_payload(
        input_json=watch_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=journal_jsonl,
        generated_at_utc="2026-05-28T06:15:00+00:00",
    )

    assert payload["summary"]["new_plans_appended"] == 2
    assert payload["summary"]["by_strategy"] == {"bucket_flip_printed_YES": 1, "bucket_flip_upper_NO": 1}
    assert payload["summary"]["by_region"] == {"Asia": 2}
    assert payload["summary"]["asia_plans"] == 2
    assert plans_jsonl.exists()
    assert journal_jsonl.exists()


def test_bucket_flip_strategy_simulator_records_below_min_missed_entries(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    missed_jsonl = tmp_path / "missed.jsonl"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "printed_bucket_yes_entry_watch",
                    "icao": "NZWN",
                    "city": "Wellington",
                    "region": "Oceania",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 16,
                    "market_unit": "C",
                    "printed_yes": 0.0015,
                    "upper_bucket_label": "17",
                    "upper_yes": 0.9945,
                    "upper_no": 0.0055,
                },
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "NZWN",
                    "city": "Wellington",
                    "region": "Oceania",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 16,
                    "market_unit": "C",
                    "printed_yes": 0.0015,
                    "upper_bucket_label": "17",
                    "upper_yes": 0.9945,
                    "upper_no": 0.0055,
                },
            ]
        },
    )

    payload = build_sim_payload(
        input_json=watch_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=journal_jsonl,
        missed_entry_journal_jsonl=missed_jsonl,
        generated_at_utc="2026-05-28T06:15:00+00:00",
    )

    assert payload["summary"]["new_plans_appended"] == 0
    assert payload["summary"]["new_missed_entries_appended"] == 2
    assert payload["summary"]["missed_by_strategy"] == {"bucket_flip_printed_YES": 1, "bucket_flip_upper_NO": 1}
    assert missed_jsonl.exists()
    assert all("entry_price_below_min" in row["missed_reason"] for row in payload["missed_entry_rows"])


def test_bucket_flip_exit_monitor_scores_yes_and_no_targets(tmp_path: Path) -> None:
    plans_jsonl = tmp_path / "plans.jsonl"
    snapshots_jsonl = tmp_path / "snapshots.jsonl"
    topology_json = tmp_path / "topology.json"
    plans = [
        {
            "plan_key": "yes",
            "timestamp_utc": "2026-05-28T06:15:00+00:00",
            "strategy": "bucket_flip_printed_YES",
            "icao": "RJTT",
            "city": "Tokyo",
            "local_date": "2026-05-28",
            "side": "YES",
            "bucket_c": 27,
            "market_unit": "C",
            "entry_price": 0.30,
            "target_exit_price": 0.50,
            "stop_price": 0.15,
            "max_hold_minutes": 90,
            "simulated_shares": 3.333333,
        },
        {
            "plan_key": "no",
            "timestamp_utc": "2026-05-28T06:15:00+00:00",
            "strategy": "bucket_flip_upper_NO",
            "icao": "RJTT",
            "city": "Tokyo",
            "local_date": "2026-05-28",
            "side": "NO",
            "bucket_c": 28,
            "market_unit": "C",
            "entry_price": 0.75,
            "target_exit_price": 0.90,
            "stop_price": 0.60,
            "max_hold_minutes": 90,
            "simulated_shares": 1.333333,
        },
    ]
    plans_jsonl.write_text("\n".join(json.dumps(row) for row in plans) + "\n", encoding="utf-8")
    write_json(
        topology_json,
        {
            "rows": [
                {
                    "icao": "RJTT",
                    "city": "Tokyo",
                    "local_date": "2026-05-28",
                    "unit": "C",
                    "child_markets": [
                        {"label": "27", "yes_price": 0.70, "no_price": 0.30},
                        {"label": "28", "yes_price": 0.05, "no_price": 0.95},
                    ],
                }
            ]
        },
    )

    payload = build_exit_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=snapshots_jsonl,
        topology_json=topology_json,
        generated_at_utc="2026-05-28T06:45:00+00:00",
    )

    assert payload["summary"]["closed"] == 2
    assert payload["summary"]["wins"] == 2
    assert payload["summary"]["paper_pnl_usd"] > 0
    assert payload["summary"]["asia"]["closed"] == 2
    assert payload["summary"]["performance_by_region"]["Asia"]["wins"] == 2
    assert {row["exit_status"] for row in payload["rows"]} == {"target_hit"}


def test_bucket_flip_exit_monitor_prefers_connection_hub_cache(tmp_path: Path) -> None:
    plans_jsonl = tmp_path / "plans.jsonl"
    snapshots_jsonl = tmp_path / "snapshots.jsonl"
    topology_json = tmp_path / "topology.json"
    quote_cache_json = tmp_path / "quote_cache.json"
    plans_jsonl.write_text(
        json.dumps(
            {
                "plan_key": "yes",
                "timestamp_utc": "2026-05-28T06:15:00+00:00",
                "strategy": "bucket_flip_printed_YES",
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-05-28",
                "side": "YES",
                "bucket_c": 27,
                "market_unit": "C",
                "entry_price": 0.30,
                "target_exit_price": 0.50,
                "stop_price": 0.15,
                "max_hold_minutes": 90,
                "simulated_shares": 3.333333,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    write_json(topology_json, {"rows": []})
    write_json(
        quote_cache_json,
        {
            "rows": [
                {
                    "icao": "RJTT",
                    "city": "Tokyo",
                    "local_date": "2026-05-28",
                    "side": "YES",
                    "bucket_c": 27,
                    "market_unit": "C",
                    "price": 0.70,
                    "yes_price": 0.70,
                    "no_price": 0.30,
                    "quote_source": "polymarket_connection_hub",
                }
            ]
        },
    )

    payload = build_exit_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=snapshots_jsonl,
        connection_quote_cache_json=quote_cache_json,
        topology_json=topology_json,
        generated_at_utc="2026-05-28T06:45:00+00:00",
    )

    assert payload["summary"]["closed"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["exit_status"] == "target_hit"
