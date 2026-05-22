from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from scripts.thermal_core_paper_order_closeout import (
    build_paper_order_closeout,
    load_paper_orders,
    run_thermal_core_paper_order_closeout,
)


def paper_order(**kwargs):
    row = {
        "bucket_c": 20.0,
        "city": "Seoul",
        "icao": "RKSI",
        "local_date": "2026-05-21",
        "market_unit": "C",
        "side": "YES",
        "simulated_order_key": "2026-05-21|RKSI|confirmed_bucket_lag|YES|20|token",
        "stake_usd": 1.0,
        "thermal_core_label": "confirmed_bucket_lag",
    }
    row.update(kwargs)
    return row


def test_paper_order_closeout_resolves_paper_pnl_from_fact() -> None:
    payload = build_paper_order_closeout(
        paper_orders=[
            paper_order(bucket_c=20.0, side="YES", stake_usd=1.0),
            paper_order(bucket_c=21.0, side="NO", stake_usd=2.0, simulated_order_key="no"),
        ],
        closeout_payload={"rows": []},
        daily_facts={("RKSI", "2026-05-21"): {"actual_max_c": 20.2, "source": "fixture"}},
        reference_date=date(2026, 5, 22),
    )

    assert payload["summary"]["closed"] == 2
    assert payload["summary"]["wins"] == 2
    assert payload["summary"]["paper_pnl_usd"] == 3.0


def test_load_paper_orders_deduplicates_keys(tmp_path: Path) -> None:
    path = tmp_path / "orders.jsonl"
    row = paper_order()
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n", encoding="utf-8")

    rows = load_paper_orders(path)

    assert len(rows) == 1
    assert rows[0]["shadow_closeout_side"] == "YES"
    assert rows[0]["strategy_code"] == "THERMAL_CORE_confirmed_bucket_lag"


def test_paper_order_closeout_writes_reports(tmp_path: Path) -> None:
    orders = tmp_path / "orders.jsonl"
    closeout = tmp_path / "closeout.json"
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"
    out_csv = tmp_path / "out.csv"
    orders.write_text(json.dumps(paper_order()) + "\n", encoding="utf-8")
    closeout.write_text('{"rows":[]}', encoding="utf-8")

    payload = run_thermal_core_paper_order_closeout(
        paper_orders_jsonl=orders,
        closeout_json=closeout,
        output_json=out_json,
        output_md=out_md,
        output_csv=out_csv,
    )

    assert payload["summary"]["paper_orders"] == 1
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
