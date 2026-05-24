from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_repricing_simulator import build_payload, run_thermal_core_yes_lp_repricing_simulator


def write_corridor(path, rows):
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")


def confirmed_lag_row(**kwargs):
    row = {
        "icao": "RKSI",
        "city": "Seoul",
        "local_date": "2026-05-23",
        "side": "YES",
        "bucket_c": 20,
        "market_unit": "C",
        "thermal_core_label": "confirmed_bucket_lag",
        "thermal_core_corridor_price": 0.24,
        "actual_market_bucket": 20,
        "current_market_bucket": 20,
        "thermal_core_upper_neighbor_yes_probability": 0.42,
        "thermal_core_corridor_blockers": [],
        "yes_token_id": "yes-rksi-20",
    }
    row.update(kwargs)
    return row


def fast_warm_row(**kwargs):
    row = {
        "icao": "LEMD",
        "city": "Madrid",
        "local_date": "2026-05-23",
        "side": "YES",
        "bucket_c": 32,
        "market_unit": "C",
        "thermal_core_label": "fast_warm_breakout",
        "thermal_core_corridor_price": 0.07,
        "thermal_core_warm_rate_60m_c_h": 3.7,
        "yes_token_id": "yes-lemd-32",
    }
    row.update(kwargs)
    return row


def yes_ladder_hot_row(**kwargs):
    row = {
        "icao": "LFPG",
        "city": "Paris",
        "local_date": "2026-05-24",
        "side": "YES",
        "bucket_c": 30,
        "market_unit": "C",
        "thermal_core_label": "yes_ladder_hot",
        "thermal_core_corridor_price": 0.04,
        "actual_market_bucket": 30,
        "current_market_bucket": 30,
        "thermal_core_corridor_permission": "shadow_yes_ladder_hot",
        "thermal_core_corridor_blockers": [],
        "yes_token_id": "yes-lfpg-30",
    }
    row.update(kwargs)
    return row


def test_confirmed_lag_builds_paper_repricing_plan(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [confirmed_lag_row()])

    payload = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-23T10:00:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["summary"]["yes_lp_rows"] == 1
    assert payload["summary"]["new_paper_plans"] == 1
    assert payload["summary"]["paper_entry_rows"] == 1
    row = payload["rows"][0]
    assert row["permission"] == "paper_repricing_entry"
    assert row["real_polymarket_order_sent"] is False
    assert row["paper_only"] is True
    assert row["entry_price"] == 0.24
    assert row["target_exit_price"] == 0.396
    assert row["stop_price"] == 0.108
    assert row["max_hold_minutes"] == 35
    assert row["base_plan_key"] == "2026-05-23|RKSI|yes_lp_confirmed_bucket_repricing|20|yes-rksi-20"
    assert row["entry_snapshot_slot_utc"] == "2026-05-23T10:00:00+00:00"
    assert row["entry_price_band"] == 0.2


def test_confirmed_lag_blocks_when_bucket_not_printed_or_price_late(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(
        input_json,
        [
            confirmed_lag_row(actual_market_bucket=19),
            confirmed_lag_row(thermal_core_corridor_price=0.001, yes_token_id="yes-rksi-20-late"),
        ],
    )

    payload = build_payload(input_json=input_json, state={"plan_keys": []})

    assert payload["summary"]["new_paper_plans"] == 0
    permissions = [row["permission"] for row in payload["rows"]]
    reasons = [row["reason"] for row in payload["rows"]]
    assert permissions == ["watch_only", "watch_only"]
    assert "actual_bucket_not_printed" in reasons
    assert "too_late_or_below_tick:0.001<0.010" in reasons


def test_zero_price_does_not_divide_by_zero(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [confirmed_lag_row(thermal_core_corridor_price=0.0)])

    payload = build_payload(input_json=input_json, state={"plan_keys": []})

    assert payload["summary"]["new_paper_plans"] == 0
    row = payload["rows"][0]
    assert row["permission"] == "watch_only"
    assert row["entry_price"] == 0.0
    assert row["target_exit_price"] is None
    assert row["simulated_shares"] is None
    assert "target_gain_pct" not in row


def test_fast_warm_is_touch_repricing_plan_not_settlement_yes(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [fast_warm_row()])

    payload = build_payload(input_json=input_json, state={"plan_keys": []})

    assert payload["summary"]["paper_entry_rows"] == 1
    row = payload["rows"][0]
    assert row["strategy"] == "yes_lp_touch_repricing"
    assert row["permission"] == "paper_touch_entry"
    assert row["target_exit_price"] == 0.19
    assert row["max_hold_minutes"] == 45
    assert row["exit_rule"] == "exit_on_bucket_touch_or_price_jump"


def test_yes_ladder_hot_builds_ladder_repricing_plan(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [yes_ladder_hot_row()])

    payload = build_payload(input_json=input_json, state={"plan_keys": []})

    assert payload["summary"]["paper_entry_rows"] == 1
    row = payload["rows"][0]
    assert row["strategy"] == "yes_lp_ladder_hot_repricing"
    assert row["permission"] == "paper_ladder_entry"
    assert row["entry_price"] == 0.04
    assert row["target_exit_price"] == 0.16
    assert row["stop_price"] == 0.018
    assert row["max_hold_minutes"] == 60
    assert row["exit_rule"] == "exit_on_market_reprice_or_timeout_ladder"


def test_yes_ladder_hot_does_not_require_live_shadow_pass_but_requires_printed_bucket(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(
        input_json,
        [
            yes_ladder_hot_row(thermal_core_corridor_permission="block_shadow"),
            yes_ladder_hot_row(actual_market_bucket=29, yes_token_id="yes-lfpg-30-other"),
        ],
    )

    payload = build_payload(input_json=input_json, state={"plan_keys": []})

    assert payload["summary"]["paper_entry_rows"] == 1
    assert [row["permission"] for row in payload["rows"]] == ["paper_ladder_entry", "watch_only"]
    assert payload["rows"][1]["reason"] == "actual_bucket_not_printed"


def test_run_appends_only_new_paper_plans_and_updates_state(tmp_path):
    input_json = tmp_path / "corridor.json"
    output_json = tmp_path / "yes_lp.json"
    output_md = tmp_path / "yes_lp.md"
    output_csv = tmp_path / "yes_lp.csv"
    plans_jsonl = tmp_path / "plans.jsonl"
    state_json = tmp_path / "state.json"
    write_corridor(input_json, [confirmed_lag_row()])

    first = run_thermal_core_yes_lp_repricing_simulator(
        input_json=input_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        paper_plans_jsonl=plans_jsonl,
        state_json=state_json,
    )
    second = run_thermal_core_yes_lp_repricing_simulator(
        input_json=input_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        paper_plans_jsonl=plans_jsonl,
        state_json=state_json,
    )

    assert first["summary"]["new_paper_plans"] == 1
    assert second["summary"]["new_paper_plans"] == 0
    assert len([line for line in plans_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]) == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()


def test_run_appends_new_yes_lp_plan_in_new_time_or_price_slot(tmp_path):
    input_json = tmp_path / "corridor.json"
    output_json = tmp_path / "yes_lp.json"
    output_md = tmp_path / "yes_lp.md"
    output_csv = tmp_path / "yes_lp.csv"
    plans_jsonl = tmp_path / "plans.jsonl"
    state_json = tmp_path / "state.json"
    write_corridor(input_json, [yes_ladder_hot_row()])

    first = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-24T10:05:00+00:00",
        state={"plan_keys": []},
    )
    assert first["summary"]["new_paper_plans"] == 1
    assert first["rows"][0]["entry_snapshot_slot_utc"] == "2026-05-24T10:00:00+00:00"
    assert first["rows"][0]["entry_price_band"] == 0.0

    from scripts.thermal_core_yes_lp_repricing_simulator import persist_payload

    persist_payload(
        first,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        paper_plans_jsonl=plans_jsonl,
        state_json=state_json,
    )
    state = json.loads(state_json.read_text(encoding="utf-8"))

    same_slot = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-24T10:25:00+00:00",
        state=state,
    )
    next_slot = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-24T10:35:00+00:00",
        state=state,
    )

    assert same_slot["summary"]["new_paper_plans"] == 0
    assert next_slot["summary"]["new_paper_plans"] == 1
    assert next_slot["rows"][0]["entry_snapshot_slot_utc"] == "2026-05-24T10:30:00+00:00"

    write_corridor(input_json, [yes_ladder_hot_row(thermal_core_corridor_price=0.11)])
    new_price_band = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-24T10:10:00+00:00",
        state=state,
    )
    assert new_price_band["summary"]["new_paper_plans"] == 1
    assert new_price_band["rows"][0]["entry_price_band"] == 0.1
