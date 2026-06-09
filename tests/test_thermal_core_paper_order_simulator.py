from __future__ import annotations

import json
from pathlib import Path

from scripts import thermal_core_paper_order_simulator as simulator
from scripts.thermal_core_paper_order_simulator import (
    build_payload,
    persist_payload,
    run_thermal_core_paper_order_simulator,
)


def write_corridor(path: Path) -> None:
    payload = {
        "generated_at_utc": "2026-05-22T12:00:00+00:00",
        "rows": [
            {
                "actual_market_bucket": 28,
                "bucket_c": 29,
                "city": "Paris",
                "fresh_no_price": 0.17,
                "icao": "LFPB",
                "local_date": "2026-05-22",
                "market_unit": "C",
                "model_spread_c": 0.7,
                "polymarket_url": "https://polymarket.com/event/paris",
                "side": "NO",
                "thermal_core_actual_temp_age_min": 5,
                "thermal_core_corridor_decision": "pass_live_corridor",
                "thermal_core_corridor_permission": "live_micro_candidate",
                "thermal_core_corridor_price": 0.17,
                "thermal_core_corridor_reason": "post-peak upper NO is cheap",
                "thermal_core_corridor_score": 86.9,
                "thermal_core_label": "post_peak_upper_NO",
                "no_token_id": "no-token",
            },
            {
                "actual_market_bucket": 80,
                "bucket_c": 81,
                "city": "Dallas",
                "fresh_no_price": 0.04,
                "icao": "KDAL",
                "local_date": "2026-05-22",
                "market_unit": "F",
                "no_token_id": "no-token",
                "side": "NO",
                "thermal_core_corridor_blockers": ["post_peak_too_early_local:10.00<13.00"],
                "thermal_core_corridor_decision": "block",
                "thermal_core_corridor_permission": "blocked",
                "thermal_core_corridor_price": 0.04,
                "thermal_core_corridor_reason": "post_peak_too_early_local",
                "thermal_core_corridor_score": 95,
                "thermal_core_label": "post_peak_upper_NO",
            },
            {
                "actual_market_bucket": 26,
                "bucket_c": 28,
                "city": "Madrid",
                "fresh_no_price": 0.24,
                "icao": "LEMD",
                "local_date": "2026-05-22",
                "market_unit": "C",
                "no_token_id": "pre-peak-no-token",
                "side": "NO",
                "thermal_core_corridor_decision": "pass_shadow_corridor",
                "thermal_core_corridor_permission": "shadow_pre_peak_stall",
                "thermal_core_corridor_price": 0.24,
                "thermal_core_corridor_reason": "pre-peak stall shadow review",
                "thermal_core_corridor_score": 72,
                "thermal_core_label": "pre_peak_stall_upper_NO",
            },
            {
                "actual_market_bucket": 20,
                "bucket_c": 20,
                "city": "Seoul",
                "fresh_yes_price": 0.18,
                "icao": "RKSI",
                "local_date": "2026-05-22",
                "market_unit": "C",
                "yes_token_id": "confirmed-yes-token",
                "side": "YES",
                "thermal_core_corridor_decision": "pass_shadow_corridor",
                "thermal_core_corridor_permission": "shadow_repricing_exit_candidate",
                "thermal_core_corridor_price": 0.18,
                "thermal_core_corridor_reason": "confirmed lag repricing shadow",
                "thermal_core_corridor_score": 65,
                "thermal_core_label": "confirmed_bucket_lag",
            },
            {
                "actual_market_bucket": 29,
                "bucket_c": 30,
                "city": "Madrid",
                "fresh_yes_price": 0.07,
                "icao": "LEMD",
                "local_date": "2026-05-22",
                "market_unit": "C",
                "yes_token_id": "fast-warm-yes-token",
                "side": "YES",
                "thermal_core_corridor_decision": "pass_touch_exit_corridor",
                "thermal_core_corridor_permission": "shadow_touch_exit",
                "thermal_core_corridor_price": 0.07,
                "thermal_core_corridor_reason": "fast warm touch exit shadow",
                "thermal_core_corridor_score": 77,
                "thermal_core_label": "fast_warm_breakout",
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_simulator_creates_paper_order_for_live_pass_and_journals_all_rows(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    output_json = tmp_path / "report.json"
    output_md = tmp_path / "report.md"
    output_csv = tmp_path / "report.csv"
    source_audit = tmp_path / "source_audit.json"
    write_corridor(corridor)
    source_audit.write_text(json.dumps({"rows": []}), encoding="utf-8")

    payload = run_thermal_core_paper_order_simulator(
        input_json=corridor,
        source_audit_json=source_audit,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        append=False,
    )

    assert payload["summary"]["source_rows"] == 5
    assert payload["summary"]["would_place_live_if_enabled"] == 1
    assert payload["summary"]["simulated_orders_new"] == 4
    assert payload["summary"]["promotion_required_before_live"] == 3
    assert payload["summary"]["journal_rows_appended"] == 5
    assert payload["simulated_orders"][0]["side"] == "NO"
    assert payload["simulated_orders"][0]["icao"] == "LFPB"
    assert payload["simulated_orders"][1]["icao"] == "LEMD"
    assert payload["simulated_orders"][1]["paper_trade_mode"] == "pre_peak_stall_shadow_probe"
    assert payload["simulated_orders"][1]["would_place_live_if_enabled"] is False
    assert payload["simulated_orders"][1]["promotion_required_before_live"] is True
    assert payload["simulated_orders"][2]["paper_trade_mode"] == "confirmed_lag_repricing_shadow_probe"
    assert payload["simulated_orders"][3]["paper_trade_mode"] == "fast_warm_touch_exit_shadow_probe"
    assert payload["simulated_orders"][0]["real_polymarket_order_sent"] is False
    assert payload["all_current_rows"][1]["decision"] == "block"


def test_simulator_respects_min_share_stake_for_expensive_yes(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    write_corridor(corridor)

    payload = build_payload(input_json=corridor, generated_at_utc="2026-05-22T12:00:00+00:00")

    order = payload["simulated_orders"][0]
    assert order["price"] == 0.17
    assert order["base_stake_usd"] == 1.0
    assert order["min_order_stake_usd"] == 0.85
    assert order["stake_usd"] == 1.0
    assert order["simulated_shares"] > 5


def test_simulator_deduplicates_orders_but_keeps_throttled_journal_state(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    source_audit = tmp_path / "source_audit.json"
    output_json = tmp_path / "report.json"
    output_md = tmp_path / "report.md"
    output_csv = tmp_path / "report.csv"
    orders = tmp_path / "orders.jsonl"
    journal = tmp_path / "journal.jsonl"
    state = tmp_path / "state.json"
    write_corridor(corridor)
    source_audit.write_text(json.dumps({"rows": []}), encoding="utf-8")

    first = build_payload(
        input_json=corridor,
        source_audit_json=source_audit,
        generated_at_utc="2026-05-22T12:00:00+00:00",
    )
    persist_payload(
        first,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        orders_jsonl=orders,
        journal_jsonl=journal,
        state_json=state,
        append=True,
    )
    second = build_payload(
        input_json=corridor,
        source_audit_json=source_audit,
        generated_at_utc="2026-05-22T12:05:00+00:00",
        state=json.loads(state.read_text()),
    )

    assert second["summary"]["simulated_orders_new"] == 0
    assert second["summary"]["simulated_orders_duplicate"] == 4
    assert second["summary"]["journal_rows_appended"] == 0


def test_simulator_recurs_pre_peak_stall_snapshot_in_new_time_slot(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    source_audit = tmp_path / "source_audit.json"
    output_json = tmp_path / "report.json"
    output_md = tmp_path / "report.md"
    output_csv = tmp_path / "report.csv"
    orders = tmp_path / "orders.jsonl"
    journal = tmp_path / "journal.jsonl"
    state = tmp_path / "state.json"
    write_corridor(corridor)
    source_audit.write_text(json.dumps({"rows": []}), encoding="utf-8")

    first = build_payload(
        input_json=corridor,
        source_audit_json=source_audit,
        generated_at_utc="2026-05-22T12:00:00+00:00",
    )
    persist_payload(
        first,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        orders_jsonl=orders,
        journal_jsonl=journal,
        state_json=state,
        append=True,
    )
    next_slot = build_payload(
        input_json=corridor,
        source_audit_json=source_audit,
        generated_at_utc="2026-05-22T12:35:00+00:00",
        state=json.loads(state.read_text()),
    )

    assert next_slot["summary"]["simulated_orders_new"] == 1
    order = next_slot["simulated_orders"][0]
    assert order["thermal_core_label"] == "pre_peak_stall_upper_NO"
    assert order["entry_snapshot_slot_utc"] == "2026-05-22T12:30:00+00:00"
    assert order["entry_price_band"] == 0.25
    assert "slot=2026-05-22T12:30:00+00:00" in order["simulated_order_key"]


def test_simulator_adds_no_trade_journal_rows_for_runtime_city_coverage(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    source_audit = tmp_path / "source_audit.json"
    write_corridor(corridor)
    source_audit.write_text(
        json.dumps(
            {
                "rows": [
                    {"icao": "LFPB", "city": "Paris", "canonical_date": "2026-05-22", "status": "warning"},
                    {
                        "icao": "LLBG",
                        "city": "Tel Aviv",
                        "canonical_date": "2026-05-22",
                        "status": "warning",
                        "thermal_opportunity": "no_clear_trade_edge",
                        "issues": "preview_blocked",
                        "actual_bucket": "26",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=corridor,
        source_audit_json=source_audit,
        generated_at_utc="2026-05-22T12:00:00+00:00",
    )

    assert payload["summary"]["source_rows"] == 5
    assert payload["summary"]["source_audit_rows"] == 2
    assert payload["summary"]["coverage_rows_added"] == 1
    assert payload["summary"]["runtime_city_count"] == 2
    assert payload["summary"]["covered_city_count"] == 5
    assert payload["summary"]["missing_city_count"] == 0
    no_trade = [row for row in payload["all_current_rows"] if row["icao"] == "LLBG"][0]
    assert no_trade["decision"] == "no_core_candidate"
    assert no_trade["permission"] == "no_trade"


def test_simulator_records_shadow_hypothetical_when_review_path_is_not_promoted(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 20,
                        "bucket_c": 20,
                        "city": "Seoul",
                        "fresh_yes_price": 0.18,
                        "icao": "RKSI",
                        "local_date": "2026-05-22",
                        "market_unit": "C",
                        "side": "YES",
                        "thermal_core_corridor_blockers": ["review_verdict_not_confirmed_lag:shadow_only"],
                        "thermal_core_corridor_decision": "block",
                        "thermal_core_corridor_permission": "blocked",
                        "thermal_core_corridor_price": 0.18,
                        "thermal_core_corridor_reason": "review not promoted",
                        "thermal_core_corridor_score": 61,
                        "thermal_core_label": "confirmed_bucket_lag",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=corridor,
        source_audit_json=tmp_path / "missing_source_audit.json",
        generated_at_utc="2026-05-22T12:00:00+00:00",
    )

    assert payload["summary"]["simulated_orders_new"] == 1
    order = payload["simulated_orders"][0]
    assert order["hypothetical_shadow_entry"] is True
    assert order["would_place_live_if_enabled"] is False
    assert order["paper_trade_mode"] == "confirmed_lag_repricing_hypothetical_shadow_probe"


def test_simulator_records_yes_ladder_hot_shadow_probe(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 84,
                        "bucket_c": 84,
                        "city": "Atlanta",
                        "fresh_yes_price": 0.24,
                        "icao": "KATL",
                        "local_date": "2026-05-24",
                        "market_unit": "F",
                        "side": "YES",
                        "thermal_core_corridor_decision": "pass_shadow_corridor",
                        "thermal_core_corridor_permission": "shadow_yes_ladder_hot",
                        "thermal_core_corridor_price": 0.24,
                        "thermal_core_corridor_reason": "yes ladder hot shadow",
                        "thermal_core_corridor_score": 88,
                        "thermal_core_label": "yes_ladder_hot",
                        "yes_token_id": "yes-ladder-token",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=corridor,
        source_audit_json=tmp_path / "missing_source_audit.json",
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["simulated_orders_new"] == 0
    assert payload["summary"]["cut_policy_blocked_rows"] == 1
    assert payload["summary"]["cut_policy_blocked_by_reason"] == {
        "global_strategy_family_cut:yes_ladder_hot": 1
    }
    row = payload["all_current_rows"][0]
    assert row["simulation_cut_policy_blocked"] is True
    assert row["simulation_cut_policy_reason"] == "global_strategy_family_cut:yes_ladder_hot"
    assert row["would_place_live_if_enabled"] is False


def test_simulator_records_printed_bucket_market_lag_shadow_probe(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 31,
                        "bucket_c": 31,
                        "city": "Paris",
                        "fresh_yes_price": 0.24,
                        "icao": "LFPB",
                        "local_date": "2026-05-24",
                        "market_unit": "C",
                        "side": "YES",
                        "thermal_core_corridor_decision": "pass_shadow_corridor",
                        "thermal_core_corridor_permission": "shadow_printed_bucket_market_lag",
                        "thermal_core_corridor_price": 0.24,
                        "thermal_core_corridor_reason": "printed bucket lag shadow",
                        "thermal_core_corridor_score": 88,
                        "thermal_core_label": "printed_bucket_market_lag",
                        "yes_token_id": "printed-bucket-token",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=corridor,
        source_audit_json=tmp_path / "missing_source_audit.json",
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["simulated_orders_new"] == 0
    assert payload["summary"]["cut_policy_blocked_rows"] == 1
    assert payload["summary"]["cut_policy_blocked_by_reason"] == {
        "global_strategy_family_cut:printed_bucket_market_lag": 1
    }
    row = payload["all_current_rows"][0]
    assert row["simulation_cut_policy_blocked"] is True
    assert row["simulation_cut_policy_reason"] == "global_strategy_family_cut:printed_bucket_market_lag"
    assert row["would_place_live_if_enabled"] is False


def test_simulator_blocks_city_quarantined_rows_before_pair_rules(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 29,
                        "bucket_c": 29,
                        "city": "Hong Kong",
                        "fresh_yes_price": 0.18,
                        "icao": "HKO",
                        "local_date": "2026-05-24",
                        "market_unit": "C",
                        "side": "YES",
                        "thermal_core_corridor_decision": "pass_shadow_corridor",
                        "thermal_core_corridor_permission": "shadow_repricing_exit_candidate",
                        "thermal_core_corridor_price": 0.18,
                        "thermal_core_corridor_reason": "confirmed lag shadow",
                        "thermal_core_corridor_score": 88,
                        "thermal_core_label": "confirmed_bucket_lag",
                        "yes_token_id": "confirmed-token",
                    },
                    {
                        "actual_market_bucket": 21,
                        "bucket_c": 23,
                        "city": "Munich",
                        "fresh_no_price": 0.22,
                        "icao": "EDDM",
                        "local_date": "2026-05-24",
                        "market_unit": "C",
                        "side": "NO",
                        "thermal_core_corridor_decision": "pass_shadow_corridor",
                        "thermal_core_corridor_permission": "shadow_pre_peak_stall",
                        "thermal_core_corridor_price": 0.22,
                        "thermal_core_corridor_reason": "pre-peak stall shadow",
                        "thermal_core_corridor_score": 71,
                        "thermal_core_label": "pre_peak_stall_upper_NO",
                        "no_token_id": "prepeak-token",
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        input_json=corridor,
        source_audit_json=tmp_path / "missing_source_audit.json",
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["simulated_orders_new"] == 0
    assert payload["summary"]["cut_policy_blocked_rows"] == 2
    assert payload["summary"]["cut_policy_blocked_by_reason"] == {
        "city_quarantine:EDDM": 1,
        "city_quarantine:HKO": 1,
    }
    reasons = {row["simulation_cut_policy_reason"] for row in payload["all_current_rows"]}
    assert reasons == {
        "city_quarantine:EDDM",
        "city_quarantine:HKO",
    }


def test_simulator_keeps_pair_blacklist_for_non_quarantine_city(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    corridor.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "actual_market_bucket": 20,
                        "bucket_c": 20,
                        "city": "Seoul",
                        "fresh_yes_price": 0.18,
                        "icao": "RKSI",
                        "local_date": "2026-05-24",
                        "market_unit": "C",
                        "side": "YES",
                        "thermal_core_corridor_decision": "pass_shadow_corridor",
                        "thermal_core_corridor_permission": "shadow_repricing_exit_candidate",
                        "thermal_core_corridor_price": 0.18,
                        "thermal_core_corridor_reason": "confirmed lag shadow",
                        "thermal_core_corridor_score": 88,
                        "thermal_core_label": "confirmed_bucket_lag",
                        "yes_token_id": "confirmed-token",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    original = set(simulator.PAIR_LEVEL_STRATEGY_BLACKLIST)
    simulator.PAIR_LEVEL_STRATEGY_BLACKLIST = set(original) | {("confirmed_bucket_lag", "RKSI")}
    try:
        payload = build_payload(
            input_json=corridor,
            source_audit_json=tmp_path / "missing_source_audit.json",
            generated_at_utc="2026-05-24T12:00:00+00:00",
        )
    finally:
        simulator.PAIR_LEVEL_STRATEGY_BLACKLIST = original

    assert payload["summary"]["cut_policy_blocked_by_reason"] == {
        "pair_blacklist:confirmed_bucket_lag:RKSI": 1
    }
