from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_bucket_flip_exit_monitor import build_payload as build_exit_payload
from scripts.thermal_core_bucket_flip_strategy_scoreboard import build_payload as build_scoreboard_payload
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
    assert payload["summary"]["by_strategy"] == {"bucket_flip_printed_YES": 1, "bucket_flip_upper_NO_reversal": 1}
    assert payload["summary"]["by_region"] == {"Asia": 2}
    assert payload["summary"]["asia_plans"] == 2
    assert plans_jsonl.exists()
    assert journal_jsonl.exists()


def test_bucket_flip_strategy_simulator_routes_ultra_cheap_busan_yes_to_sniper_lane(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "printed_bucket_yes_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-29",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.04,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.82,
                    "upper_no": 0.18,
                },
                {
                    "action": "printed_bucket_yes_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-29",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.30,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.40,
                    "upper_no": 0.60,
                },
            ]
        },
    )

    payload = build_sim_payload(
        input_json=watch_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=journal_jsonl,
        generated_at_utc="2026-05-29T06:15:00+00:00",
    )

    assert payload["summary"]["new_plans_appended"] == 2
    strategies = [row["strategy"] for row in payload["rows"]]
    assert strategies == ["bucket_flip_busan_printed_YES_sniper", "bucket_flip_printed_YES"]
    sniper = payload["rows"][0]
    assert sniper["strategy_family"] == "bucket_flip_printed_YES"
    assert sniper["permission"] == "paper_bucket_flip_busan_yes_sniper_entry"
    assert sniper["target_exit_price"] == 0.24


def test_bucket_flip_strategy_simulator_routes_false_upper_leader_to_neighbor_flip(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "printed_bucket_yes_entry_watch",
                    "icao": "LEMD",
                    "city": "Madrid",
                    "local_date": "2026-05-29",
                    "actual_market_bucket": 36,
                    "market_unit": "C",
                    "printed_yes": 0.28,
                    "upper_bucket_label": "37",
                    "upper_yes": 0.52,
                    "upper_no": 0.48,
                }
            ]
        },
    )

    payload = build_sim_payload(
        input_json=watch_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=journal_jsonl,
        generated_at_utc="2026-05-29T16:45:00+00:00",
    )

    assert payload["summary"]["new_plans_appended"] == 1
    plan = payload["rows"][0]
    assert plan["strategy"] == "neighbor_bucket_flip"
    assert plan["strategy_family"] == "bucket_flip"
    assert plan["permission"] == "paper_neighbor_bucket_flip_entry"
    assert plan["bucket_c"] == 36
    assert plan["false_leader_bucket_c"] == 37
    assert plan["neighbor_edge"] == 0.24


def test_bucket_flip_strategy_simulator_splits_upper_no_bands(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    missed_jsonl = tmp_path / "missed.jsonl"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.40,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.82,
                    "upper_no": 0.18,
                },
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.40,
                    "upper_bucket_label": "29",
                    "upper_yes": 0.45,
                    "upper_no": 0.55,
                },
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.40,
                    "upper_bucket_label": "30",
                    "upper_yes": 0.94,
                    "upper_no": 0.06,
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

    assert payload["summary"]["new_plans_appended"] == 2
    assert payload["summary"]["new_missed_entries_appended"] == 1
    assert {row["strategy"] for row in payload["rows"]} == {
        "bucket_flip_upper_NO_compression",
        "bucket_flip_upper_NO_reversal",
    }
    assert {row["strategy_family"] for row in payload["rows"]} == {"bucket_flip_upper_NO"}
    assert payload["missed_entry_rows"][0]["missed_reason"].startswith("upper_no_below_split_floor")


def test_bucket_flip_strategy_simulator_quarantines_scoreboard_blocked_branch(tmp_path: Path) -> None:
    watch_json = tmp_path / "watch.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    journal_jsonl = tmp_path / "journal.jsonl"
    missed_jsonl = tmp_path / "missed.jsonl"
    scoreboard_json = tmp_path / "scoreboard.json"
    write_json(
        watch_json,
        {
            "rows": [
                {
                    "action": "upper_bucket_no_entry_watch",
                    "icao": "RKPK",
                    "city": "Busan",
                    "local_date": "2026-05-28",
                    "actual_market_bucket": 27,
                    "market_unit": "C",
                    "printed_yes": 0.40,
                    "upper_bucket_label": "28",
                    "upper_yes": 0.45,
                    "upper_no": 0.55,
                }
            ]
        },
    )
    write_json(
        scoreboard_json,
        {
            "quarantine_rows": [
                {
                    "scope": "strategy",
                    "key": "bucket_flip_upper_NO_reversal",
                    "status": "paper_only_quarantine",
                }
            ]
        },
    )

    payload = build_sim_payload(
        input_json=watch_json,
        plans_jsonl=plans_jsonl,
        signal_journal_jsonl=journal_jsonl,
        missed_entry_journal_jsonl=missed_jsonl,
        scoreboard_json=scoreboard_json,
        generated_at_utc="2026-05-28T06:15:00+00:00",
    )

    assert payload["summary"]["candidate_plans_this_run"] == 1
    assert payload["summary"]["quarantine_blocked_plans_this_run"] == 1
    assert payload["summary"]["new_plans_appended"] == 0
    assert payload["summary"]["new_missed_entries_appended"] == 1
    assert payload["missed_entry_rows"][0]["missed_reason"] == "paper_only_quarantine:strategy:bucket_flip_upper_NO_reversal"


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
    reasons = {row["strategy"]: row["missed_reason"] for row in payload["missed_entry_rows"]}
    assert reasons["bucket_flip_printed_YES"].startswith("entry_price_below_min")
    assert reasons["bucket_flip_upper_NO"].startswith("upper_no_below_split_floor")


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


def test_bucket_flip_strategy_scoreboard_groups_split_family_and_quarantine(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    rows = []
    for idx in range(21):
        rows.append(
            {
                "plan_key": f"bad-{idx}",
                "strategy": "bucket_flip_upper_NO_compression",
                "strategy_family": "bucket_flip_upper_NO",
                "region": "Asia",
                "icao": "ZGSZ",
                "city": "Shenzhen",
                "exit_status": "stop_hit",
                "is_closed": True,
                "entry_price": 0.18,
                "exit_price": 0.10,
                "paper_pnl_usd": -0.4,
            }
        )
    rows.append(
        {
            "plan_key": "legacy",
            "strategy": "bucket_flip_upper_NO",
            "region": "Asia",
            "icao": "RJTT",
            "city": "Tokyo",
            "exit_status": "target_hit",
            "is_closed": True,
            "entry_price": 0.55,
            "exit_price": 0.75,
            "paper_pnl_usd": 0.3,
        }
    )
    write_json(exit_json, {"rows": rows})

    payload = build_scoreboard_payload(exit_monitor_json=exit_json, generated_at_utc="2026-05-28T08:00:00+00:00")

    family = {row["name"]: row for row in payload["family_rows"]}
    assert family["bucket_flip_upper_NO"]["closed"] == 22
    assert payload["summary"]["quarantine_count"] >= 1
    assert any(row["key"] == "bucket_flip_upper_NO_compression" for row in payload["quarantine_rows"])
    assert payload["legacy_upper_no_backfill"]["would_keep"] == 1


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


def test_bucket_flip_exit_monitor_filters_large_snapshot_history(tmp_path: Path) -> None:
    plans_jsonl = tmp_path / "plans.jsonl"
    snapshots_jsonl = tmp_path / "snapshots.jsonl"
    quote_cache_json = tmp_path / "quote_cache.json"
    topology_json = tmp_path / "topology.json"
    plans_jsonl.write_text(
        json.dumps(
            {
                "plan_key": "wanted",
                "timestamp_utc": "2026-05-28T06:15:00+00:00",
                "strategy": "bucket_flip_printed_YES",
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-05-28",
                "side": "YES",
                "bucket_c": 27,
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
    noisy = [
        {
            "timestamp_utc": "2026-05-28T06:20:00+00:00",
            "icao": "KSEA",
            "local_date": "2026-05-28",
            "side": "YES",
            "bucket_c": 70,
            "price": 0.99,
        }
        for _ in range(100)
    ]
    wanted = {
        "timestamp_utc": "2026-05-28T06:45:00+00:00",
        "icao": "RJTT",
        "local_date": "2026-05-28",
        "side": "YES",
        "bucket_c": 27,
        "price": 0.7,
    }
    snapshots_jsonl.write_text("\n".join(json.dumps(row) for row in [*noisy, wanted]) + "\n", encoding="utf-8")
    write_json(quote_cache_json, {"rows": []})
    write_json(topology_json, {"rows": []})

    payload = build_exit_payload(
        plans_jsonl=plans_jsonl,
        quote_snapshots_jsonl=snapshots_jsonl,
        connection_quote_cache_json=quote_cache_json,
        topology_json=topology_json,
        generated_at_utc="2026-05-28T06:45:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    assert payload["summary"]["quote_snapshot_rows"] == 1
    assert payload["rows"][0]["exit_status"] == "target_hit"
