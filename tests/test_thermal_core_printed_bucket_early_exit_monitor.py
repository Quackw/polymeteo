from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_printed_bucket_early_exit_monitor import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def early_order(**kwargs) -> dict:
    row = {
        "timestamp_utc": "2026-05-24T12:00:00+00:00",
        "entry_policy": "printed_bucket_market_lag_early_repricing",
        "exit_policy": "target_stop_timeout",
        "target_exit_yes_price": 0.70,
        "stop_exit_yes_price": 0.08,
        "timeout_minutes": 90,
        "stake_usd": 1.0,
        "simulated_shares": 3.0303,
        "price": 0.33,
        "side": "YES",
        "bucket_c": 30,
        "market_unit": "C",
        "bucket_display": "30C",
        "icao": "LIMC",
        "city": "Milan",
        "local_date": "2026-05-24",
        "early_signal_signature": "2026-05-24|LIMC|printed_bucket_market_lag|YES|30|0.325",
    }
    row.update(kwargs)
    return row


def topology_payload(price: float) -> dict:
    return {
        "rows": [
            {
                "icao": "LIMC",
                "city": "Milan",
                "local_date": "2026-05-24",
                "unit": "C",
                "child_markets": [
                    {
                        "label": "30C",
                        "bucket_c": 30,
                        "yes_price": price,
                        "yes_token_id": "yes-token-30",
                        "active": True,
                    }
                ],
            }
        ]
    }


def test_printed_bucket_early_exit_closes_target_hit(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, topology_payload(0.72))

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T12:10:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "target_hit"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] > 0
    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["win_rate_closed"] == 1.0


def test_printed_bucket_early_exit_closes_stop_hit(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, topology_payload(0.07))

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T12:15:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "stop_hit"
    assert row["paper_pnl_usd"] < 0
    assert payload["summary"]["losses_or_flat"] == 1


def test_printed_bucket_early_exit_times_out_with_latest_quote(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, topology_payload(0.42))

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T13:45:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "timeout"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] > 0


def test_printed_bucket_early_exit_keeps_missing_quote_pending(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, {"rows": []})

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T12:15:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "pending_quote_missing"
    assert row["is_closed"] is False
    assert payload["summary"]["missing_quote_rows"] == 1


def test_printed_bucket_early_exit_uses_connection_hub_cache(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    quote_cache = tmp_path / "quote_cache.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, {"rows": []})
    write_json(
        quote_cache,
        {
            "rows": [
                {
                    "icao": "LIMC",
                    "city": "Milan",
                    "local_date": "2026-05-24",
                    "side": "YES",
                    "bucket_c": 30,
                    "price": 0.72,
                    "yes_price": 0.72,
                    "yes_token_id": "yes-token-30",
                    "market_unit": "C",
                    "quote_source": "polymarket_connection_hub",
                }
            ]
        },
    )

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        connection_quote_cache_json=quote_cache,
        topology_json=topology,
        generated_at_utc="2026-05-24T12:10:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "target_hit"
    assert row["quote_match_source"] == "quote_snapshot_journal"
    assert payload["summary"]["quote_snapshots_appended"] == 1


def test_printed_bucket_early_exit_filters_snapshot_history_to_order_keys(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, {"rows": []})
    write_jsonl(
        snapshots,
        [
            {
                "timestamp_utc": "2026-05-24T12:05:00+00:00",
                "icao": "LIMC",
                "local_date": "2026-05-24",
                "bucket_c": 30,
                "side": "YES",
                "yes_price": 0.71,
            },
            {
                "timestamp_utc": "2026-05-24T12:05:00+00:00",
                "icao": "KDEN",
                "local_date": "2026-05-24",
                "bucket_c": 70,
                "side": "YES",
                "yes_price": 0.99,
            },
        ],
    )

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T12:10:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    assert payload["summary"]["quote_snapshot_rows"] == 1
    assert payload["rows"][0]["exit_status"] == "target_hit"
    assert payload["rows"][0]["quote_sequence_count"] == 1
