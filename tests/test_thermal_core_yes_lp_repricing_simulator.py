from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_repricing_simulator import build_payload, run_thermal_core_yes_lp_repricing_simulator


def write_corridor(path, rows):
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def confirmed_lag_row(**kwargs):
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "local_date": "2026-05-23",
        "side": "YES",
        "bucket_c": 26,
        "market_unit": "C",
        "thermal_core_label": "confirmed_bucket_lag",
        "thermal_core_corridor_price": 0.24,
        "actual_market_bucket": 26,
        "current_market_bucket": 26,
        "thermal_core_upper_neighbor_yes_probability": 0.42,
        "thermal_core_corridor_blockers": [],
        "yes_token_id": "yes-llbg-26",
    }
    row.update(kwargs)
    return row


def printed_bucket_row(**kwargs):
    row = confirmed_lag_row(
        icao="LIMC",
        city="Milan",
        local_date="2026-05-24",
        thermal_core_label="printed_bucket_market_lag",
        thermal_core_corridor_price=0.31,
        bucket_c=30,
        actual_market_bucket=30,
        current_market_bucket=30,
        yes_token_id="yes-limc-30",
    )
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
    assert row["base_plan_key"] == "2026-05-23|LLBG|yes_lp_confirmed_bucket_repricing|26|yes-llbg-26"
    assert row["entry_snapshot_slot_utc"] == "2026-05-23T10:00:00+00:00"
    assert row["entry_price_band"] == 0.2


def test_confirmed_lag_blocks_city_outside_positive_v2_whitelist(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [confirmed_lag_row(icao="NZWN", city="Wellington", yes_token_id="yes-nzwn-26")])

    payload = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-23T10:00:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "watch_only"
    assert row["confirmed_lag_city_tier"] == "source_repair_watch"
    assert row["station_settlement_status"] == "source_repair_watch"
    assert row["confirmed_lag_v2_paper_allowed"] is False
    assert "confirmed_lag_city_admission_gate:NZWN:source_repair_watch" in row["reason"]
    assert payload["summary"]["new_paper_plans"] == 0


def test_confirmed_lag_positive_city_v2_can_collect_despite_dead_overall_subtype(tmp_path):
    input_json = tmp_path / "corridor.json"
    subtype_audit = tmp_path / "subtype_audit.json"
    write_corridor(input_json, [confirmed_lag_row()])
    write_json(
        subtype_audit,
        {
            "rows": [
                {
                    "strategy": "yes_lp_confirmed_bucket_repricing",
                    "subtype_verdict": "dead_keep_shadow",
                    "subtype_reason": "negative/weak edge from excluded cities",
                }
            ]
        },
    )

    payload = build_payload(
        input_json=input_json,
        subtype_audit_json=subtype_audit,
        generated_at_utc="2026-05-23T10:00:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "paper_repricing_entry"
    assert row["confirmed_lag_city_tier"] == "v2_whitelist"
    assert row["station_settlement_status"] == "v2_allowed_with_coastal_cap_audit"
    assert row["confirmed_lag_v2_paper_allowed"] is True
    assert row["subtype_verdict"] == "dead_keep_shadow"
    assert "confirmed_lag_positive_city_whitelist_v2_allows_shadow_collection" in row["reason"]
    assert payload["summary"]["new_paper_plans"] == 1


def test_confirmed_lag_subtype_audit_city_tier_can_gate_whitelist_city(tmp_path):
    input_json = tmp_path / "corridor.json"
    subtype_audit = tmp_path / "subtype_audit.json"
    write_corridor(input_json, [confirmed_lag_row()])
    write_json(
        subtype_audit,
        {
            "confirmed_lag_city_tiers": [
                {
                    "icao": "LLBG",
                    "city_tier": "source_repair_watch",
                    "v2_paper_allowed": False,
                    "station_settlement_status": "source_repair_watch",
                    "re_admission_requirement": "repair LLBG settlement path before paper",
                }
            ]
        },
    )

    payload = build_payload(
        input_json=input_json,
        subtype_audit_json=subtype_audit,
        generated_at_utc="2026-05-23T10:00:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "confirmed_lag_station_settlement_gate"
    assert row["confirmed_lag_city_tier"] == "source_repair_watch"
    assert row["confirmed_lag_v2_paper_allowed"] is False
    assert "repair LLBG settlement path before paper" in row["reason"]
    assert payload["summary"]["confirmed_lag_station_settlement_gated_rows"] == 1
    assert payload["summary"]["new_paper_plans"] == 0


def test_printed_bucket_yes_lp_carries_distinct_audit_metadata(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(input_json, [printed_bucket_row()])

    payload = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["strategy"] == "yes_lp_printed_bucket_market_lag_repricing"
    assert row["permission"] == "paper_repricing_entry"
    assert row["promotion_class"] == "printed_bucket_market_lag"
    assert row["entry_policy"] == "printed_bucket_market_lag_yes_lp_repricing"
    assert row["evidence_lane"] == "printed_bucket_market_lag_yes_lp"
    assert row["requires_exit_proof"] is True
    assert row["hold_to_settlement_allowed"] is False
    assert row["never_hold_to_settlement"] is True


def test_printed_bucket_yes_lp_skips_duplicate_early_order_same_price_band(tmp_path):
    input_json = tmp_path / "corridor.json"
    early_orders = tmp_path / "early_orders.jsonl"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_jsonl(
        early_orders,
        [
            {
                "entry_policy": "printed_bucket_market_lag_early_repricing",
                "side": "YES",
                "icao": "LIMC",
                "local_date": "2026-05-24",
                "bucket_c": 30,
                "price": 0.325,
                "yes_token_id": "yes-limc-30",
            }
        ],
    )

    payload = build_payload(
        input_json=input_json,
        printed_bucket_early_orders_jsonl=early_orders,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "deduped_cross_lane"
    assert row["cross_lane_duplicate"] is True
    assert payload["summary"]["new_paper_plans"] == 0
    assert payload["summary"]["cross_lane_duplicates"] == 1
    assert payload["appendable_paper_plans"] == []


def test_printed_bucket_yes_lp_allows_new_price_band_after_early_order(tmp_path):
    input_json = tmp_path / "corridor.json"
    early_orders = tmp_path / "early_orders.jsonl"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_jsonl(
        early_orders,
        [
            {
                "entry_policy": "printed_bucket_market_lag_early_repricing",
                "side": "YES",
                "icao": "LIMC",
                "local_date": "2026-05-24",
                "bucket_c": 30,
                "price": 0.225,
                "yes_token_id": "yes-limc-30",
            }
        ],
    )

    payload = build_payload(
        input_json=input_json,
        printed_bucket_early_orders_jsonl=early_orders,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["rows"][0]["permission"] == "paper_repricing_entry"
    assert payload["summary"]["new_paper_plans"] == 1
    assert payload["summary"]["cross_lane_duplicates"] == 0


def test_printed_bucket_yes_lp_dedupes_legacy_early_order_without_token(tmp_path):
    input_json = tmp_path / "corridor.json"
    early_orders = tmp_path / "early_orders.jsonl"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_jsonl(
        early_orders,
        [
            {
                "entry_policy": "printed_bucket_market_lag_early_repricing",
                "side": "YES",
                "icao": "LIMC",
                "local_date": "2026-05-24",
                "bucket_c": 30,
                "price": 0.325,
            }
        ],
    )

    payload = build_payload(
        input_json=input_json,
        printed_bucket_early_orders_jsonl=early_orders,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["rows"][0]["permission"] == "deduped_cross_lane"
    assert payload["summary"]["cross_lane_duplicates"] == 1


def test_printed_bucket_yes_lp_does_not_dedupe_different_token(tmp_path):
    input_json = tmp_path / "corridor.json"
    early_orders = tmp_path / "early_orders.jsonl"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_jsonl(
        early_orders,
        [
            {
                "entry_policy": "printed_bucket_market_lag_early_repricing",
                "side": "YES",
                "icao": "LIMC",
                "local_date": "2026-05-24",
                "bucket_c": 30,
                "price": 0.325,
                "yes_token_id": "other-token",
            }
        ],
    )

    payload = build_payload(
        input_json=input_json,
        printed_bucket_early_orders_jsonl=early_orders,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["rows"][0]["permission"] == "paper_repricing_entry"
    assert payload["summary"]["cross_lane_duplicates"] == 0


def test_yes_lp_freezes_dead_subtype_from_latest_audit(tmp_path):
    input_json = tmp_path / "corridor.json"
    subtype_audit = tmp_path / "subtype_audit.json"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_json(
        subtype_audit,
        {
            "rows": [
                {
                    "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                    "subtype_verdict": "dead_keep_shadow",
                    "subtype_reason": "negative/weak edge",
                }
            ]
        },
    )

    payload = build_payload(
        input_json=input_json,
        subtype_audit_json=subtype_audit,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "frozen_subtype"
    assert row["subtype_verdict"] == "dead_keep_shadow"
    assert payload["summary"]["new_paper_plans"] == 0
    assert payload["summary"]["frozen_subtype_rows"] == 1


def test_yes_lp_collect_more_subtype_still_allows_shadow_collection(tmp_path):
    input_json = tmp_path / "corridor.json"
    subtype_audit = tmp_path / "subtype_audit.json"
    write_corridor(input_json, [printed_bucket_row(thermal_core_corridor_price=0.31)])
    write_json(
        subtype_audit,
        {
            "rows": [
                {
                    "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                    "subtype_verdict": "collect_more",
                    "subtype_reason": "closed sample too small",
                }
            ]
        },
    )

    payload = build_payload(
        input_json=input_json,
        subtype_audit_json=subtype_audit,
        generated_at_utc="2026-05-24T09:30:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["rows"][0]["permission"] == "paper_repricing_entry"
    assert payload["summary"]["new_paper_plans"] == 1
    assert payload["summary"]["frozen_subtype_rows"] == 0


def test_confirmed_lag_blocks_when_bucket_not_printed_or_price_late(tmp_path):
    input_json = tmp_path / "corridor.json"
    write_corridor(
        input_json,
        [
            confirmed_lag_row(actual_market_bucket=19),
            confirmed_lag_row(thermal_core_corridor_price=0.001, yes_token_id="yes-llbg-26-late"),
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
        printed_bucket_early_orders_jsonl=tmp_path / "missing_early_orders.jsonl",
        subtype_audit_json=tmp_path / "missing_subtype_audit.json",
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        paper_plans_jsonl=plans_jsonl,
        state_json=state_json,
    )
    second = run_thermal_core_yes_lp_repricing_simulator(
        input_json=input_json,
        printed_bucket_early_orders_jsonl=tmp_path / "missing_early_orders.jsonl",
        subtype_audit_json=tmp_path / "missing_subtype_audit.json",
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


def test_confirmed_lag_does_not_reenter_same_base_bucket_in_new_slot(tmp_path):
    input_json = tmp_path / "corridor.json"
    output_json = tmp_path / "yes_lp.json"
    output_md = tmp_path / "yes_lp.md"
    output_csv = tmp_path / "yes_lp.csv"
    plans_jsonl = tmp_path / "plans.jsonl"
    state_json = tmp_path / "state.json"
    write_corridor(input_json, [confirmed_lag_row(thermal_core_corridor_price=0.18)])

    first = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-23T10:05:00+00:00",
        state={"plan_keys": []},
    )
    assert first["summary"]["new_paper_plans"] == 1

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
    write_corridor(input_json, [confirmed_lag_row(thermal_core_corridor_price=0.24)])

    next_slot_same_bucket = build_payload(
        input_json=input_json,
        generated_at_utc="2026-05-23T10:35:00+00:00",
        state=state,
    )

    row = next_slot_same_bucket["rows"][0]
    assert row["permission"] == "deduped_confirmed_lag_base_bucket"
    assert row["confirmed_lag_base_duplicate"] is True
    assert next_slot_same_bucket["summary"]["new_paper_plans"] == 0
    assert next_slot_same_bucket["summary"]["confirmed_lag_base_duplicates"] == 1
