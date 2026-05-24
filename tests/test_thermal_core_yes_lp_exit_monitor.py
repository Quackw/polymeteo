from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_exit_monitor import build_payload, run_thermal_core_yes_lp_exit_monitor


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def plan(**kwargs):
    row = {
        "timestamp_utc": "2026-05-23T10:00:00+00:00",
        "plan_key": "2026-05-23|RKSI|yes_lp_confirmed_bucket_repricing|20|yes-rksi-20",
        "strategy": "yes_lp_confirmed_bucket_repricing",
        "permission": "paper_repricing_entry",
        "icao": "RKSI",
        "city": "Seoul",
        "local_date": "2026-05-23",
        "side": "YES",
        "bucket_c": 20,
        "market_unit": "C",
        "entry_price": 0.24,
        "target_exit_price": 0.396,
        "stop_price": 0.108,
        "max_hold_minutes": 35,
        "stake_usd": 1.0,
        "simulated_shares": 4.1667,
    }
    row.update(kwargs)
    return row


def quote(**kwargs):
    row = {
        "icao": "RKSI",
        "local_date": "2026-05-23",
        "side": "YES",
        "bucket_c": 20,
        "thermal_core_corridor_price": 0.41,
    }
    row.update(kwargs)
    return row


def test_marks_target_hit(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.41)]})

    payload = build_payload(
        plans_jsonl=plans,
        corridor_json=corridor,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        generated_at_utc="2026-05-23T10:15:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "target_hit"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] > 0
    assert payload["summary"]["wins"] == 1


def test_marks_stop_hit(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.08)]})

    payload = build_payload(
        plans_jsonl=plans,
        corridor_json=corridor,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        generated_at_utc="2026-05-23T10:15:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "stop_hit"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] < 0
    assert payload["summary"]["losses_or_flat"] == 1


def test_marks_timeout_with_current_quote(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.25)]})

    payload = build_payload(
        plans_jsonl=plans,
        corridor_json=corridor,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        generated_at_utc="2026-05-23T10:40:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "timeout"
    assert row["is_closed"] is True
    assert row["paper_pnl_usd"] > 0


def test_keeps_pending_before_timeout(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.25)]})

    payload = build_payload(
        plans_jsonl=plans,
        corridor_json=corridor,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        generated_at_utc="2026-05-23T10:10:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "pending"
    assert row["is_closed"] is False
    assert payload["summary"]["pending"] == 1


def test_timeout_without_quote_stays_pending_quote_missing(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": []})

    payload = build_payload(
        plans_jsonl=plans,
        corridor_json=corridor,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        generated_at_utc="2026-05-23T10:40:00+00:00",
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "pending_timeout_quote_missing"
    assert row["is_closed"] is False
    assert payload["summary"]["missing_quote_rows"] == 1


def test_run_writes_outputs(tmp_path):
    plans = tmp_path / "plans.jsonl"
    corridor = tmp_path / "corridor.json"
    output_json = tmp_path / "exit.json"
    output_md = tmp_path / "exit.md"
    output_csv = tmp_path / "exit.csv"
    write_jsonl(plans, [plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.41)]})

    payload = run_thermal_core_yes_lp_exit_monitor(
        plans_jsonl=plans,
        quote_snapshots_jsonl=tmp_path / "snapshots.jsonl",
        corridor_json=corridor,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["plans"] == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()


def test_uses_quote_snapshot_when_current_corridor_row_disappears(tmp_path):
    plans = tmp_path / "plans.jsonl"
    snapshots = tmp_path / "snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [plan()])
    write_jsonl(
        snapshots,
        [
            {
                "timestamp_utc": "2026-05-23T10:12:00+00:00",
                "icao": "RKSI",
                "local_date": "2026-05-23",
                "side": "YES",
                "bucket_c": 20,
                "yes_price": 0.42,
            }
        ],
    )
    write_json(corridor, {"rows": []})

    payload = build_payload(
        plans_jsonl=plans,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        generated_at_utc="2026-05-23T10:40:00+00:00",
        append_quote_snapshots_enabled=False,
    )

    row = payload["rows"][0]
    assert row["exit_status"] == "target_hit"
    assert row["quote_match_source"] == "quote_snapshot_journal"
    assert payload["summary"]["quote_snapshot_matches"] == 1
    assert payload["summary"]["missing_quote_rows"] == 0
