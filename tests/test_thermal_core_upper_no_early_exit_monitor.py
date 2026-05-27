from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_early_exit_monitor import build_payload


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
        "entry_policy": "upper_bucket_no_lag_early_repricing",
        "exit_policy": "target_stop_timeout",
        "target_exit_no_price": 0.70,
        "stop_exit_no_price": 0.08,
        "timeout_minutes": 120,
        "stake_usd": 1.0,
        "simulated_shares": 4.1667,
        "price": 0.24,
        "side": "NO",
        "bucket_c": 23,
        "market_unit": "C",
        "bucket_display": "23C",
        "icao": "UUWW",
        "city": "Moscow",
        "local_date": "2026-05-24",
        "thermal_core_label": "post_peak_upper_NO",
        "early_signal_signature": "2026-05-24|UUWW|post_peak_upper_NO|NO|23|0.250",
    }
    row.update(kwargs)
    return row


def topology_payload(yes_price: float) -> dict:
    return {
        "rows": [
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-05-24",
                "unit": "C",
                "child_markets": [
                    {
                        "label": "23C",
                        "bucket_c": 23,
                        "yes_price": yes_price,
                        "yes_token_id": "yes-token-23",
                        "no_token_id": "no-token-23",
                        "active": True,
                    }
                ],
            }
        ]
    }


def test_upper_no_early_exit_closes_target_hit(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, topology_payload(0.20))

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
    assert row["current_no_price"] == 0.8
    assert row["paper_pnl_usd"] > 0
    assert payload["summary"]["wins"] == 1


def test_upper_no_early_exit_closes_stop_hit(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    topology = tmp_path / "topology.json"
    write_jsonl(orders, [early_order()])
    write_json(corridor, {"rows": []})
    write_json(topology, topology_payload(0.94))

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


def test_upper_no_early_exit_times_out_with_latest_quote(tmp_path: Path) -> None:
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
                "timestamp_utc": "2026-05-24T13:59:00+00:00",
                "side": "NO",
                "icao": "UUWW",
                "local_date": "2026-05-24",
                "bucket_c": 23,
                "no_price": 0.45,
            }
        ],
    )

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T14:30:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "timeout"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] > 0


def test_upper_no_early_exit_keeps_missing_quote_pending(tmp_path: Path) -> None:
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


def test_upper_no_early_exit_uses_connection_hub_cache(tmp_path: Path) -> None:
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
                    "icao": "UUWW",
                    "city": "Moscow",
                    "local_date": "2026-05-24",
                    "side": "NO",
                    "bucket_c": 23,
                    "price": 0.80,
                    "no_price": 0.80,
                    "yes_price": 0.20,
                    "no_token_id": "no-token-23",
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
    assert row["current_no_price"] == 0.8
    assert payload["summary"]["quote_snapshots_appended"] == 1


def test_upper_no_early_exit_does_not_count_target_after_deadline(tmp_path: Path) -> None:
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
                "timestamp_utc": "2026-05-24T12:30:00+00:00",
                "side": "NO",
                "icao": "UUWW",
                "local_date": "2026-05-24",
                "bucket_c": 23,
                "no_price": 0.40,
            },
            {
                "timestamp_utc": "2026-05-24T14:30:00+00:00",
                "side": "NO",
                "icao": "UUWW",
                "local_date": "2026-05-24",
                "bucket_c": 23,
                "no_price": 0.80,
            },
        ],
    )

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T14:40:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "timeout"
    assert row["exit_price"] == 0.40
    assert row["exit_timestamp_utc"] == "2026-05-24T12:30:00+00:00"
    assert row["deadline_quote_sequence_count"] == 1


def test_upper_no_early_exit_keeps_timed_out_missing_deadline_quote_pending(tmp_path: Path) -> None:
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
                "timestamp_utc": "2026-05-24T14:30:00+00:00",
                "side": "NO",
                "icao": "UUWW",
                "local_date": "2026-05-24",
                "bucket_c": 23,
                "no_price": 0.80,
            }
        ],
    )

    payload = build_payload(
        early_orders_jsonl=orders,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        topology_json=topology,
        generated_at_utc="2026-05-24T14:40:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "pending_timeout_quote_missing"
    assert row["is_closed"] is False
    assert row["deadline_quote_sequence_count"] == 0
