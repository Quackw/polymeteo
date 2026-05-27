from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_v2_exit_monitor import build_payload, run_thermal_core_yes_lp_v2_exit_monitor


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def v2_plan(**kwargs):
    row = {
        "timestamp_utc": "2026-05-25T10:00:00+00:00",
        "plan_key": "yes_lp_v2_shadow_lab|2026-05-25|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30|2026-05-25T10:00:00+00:00|0.45",
        "source_plan_key": "2026-05-25|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30|2026-05-25T10:00:00+00:00|0.45",
        "source_base_plan_key": "2026-05-25|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30",
        "mode": "thermal_core_yes_lp_v2_shadow_plan",
        "paper_only": True,
        "v2_shadow_lab": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "requires_exit_proof": True,
        "hold_to_settlement_allowed": False,
        "never_hold_to_settlement": True,
        "permission": "v2_shadow_entry",
        "source_yes_lp_permission": "frozen_subtype",
        "strategy": "yes_lp_ladder_hot_repricing",
        "promotion_class": "yes_ladder_hot",
        "entry_policy": "yes_ladder_hot_yes_lp_repricing",
        "evidence_lane": "yes_lp_v2_shadow_lab",
        "source_evidence_lane": "yes_lp_exit_monitor",
        "research_band_verdict": "research_candidate_band",
        "research_band_reason": "positive band; collect in isolated v2 shadow-lab only",
        "research_band_closed": 43,
        "research_band_win_rate_closed": 0.5349,
        "research_band_paper_pnl_usd": 6.2658,
        "research_band_median_return_pct": 108.12,
        "icao": "LFPG",
        "city": "Paris",
        "local_date": "2026-05-25",
        "side": "YES",
        "bucket_c": 30,
        "market_unit": "C",
        "entry_price": 0.47,
        "target_exit_price": 0.7,
        "stop_price": 0.212,
        "max_hold_minutes": 60,
        "stake_usd": 1.0,
        "simulated_shares": 2.1277,
        "yes_token_id": "yes-lfpg-30",
    }
    row.update(kwargs)
    return row


def quote(**kwargs):
    row = {
        "icao": "LFPG",
        "local_date": "2026-05-25",
        "side": "YES",
        "bucket_c": 30,
        "thermal_core_corridor_price": 0.72,
        "yes_token_id": "yes-lfpg-30",
    }
    row.update(kwargs)
    return row


def test_v2_exit_monitor_closes_target_hit_with_v2_metadata(tmp_path):
    plans = tmp_path / "v2_plans.jsonl"
    snapshots = tmp_path / "v2_snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    write_jsonl(plans, [v2_plan()])
    write_json(corridor, {"rows": [quote()]})

    payload = build_payload(
        plans_jsonl=plans,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        generated_at_utc="2026-05-25T10:20:00+00:00",
    )

    row = payload["rows"][0]
    assert payload["mode"] == "thermal_core_yes_lp_v2_exit_monitor"
    assert payload["summary"]["plans"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["legacy_yes_lp_ledger_touched"] is False
    assert row["exit_status"] == "target_hit"
    assert row["research_band_verdict"] == "research_candidate_band"
    assert row["source_yes_lp_permission"] == "frozen_subtype"
    assert row["live_flags_changed"] is False
    assert row["real_polymarket_order_sent"] is False


def test_v2_exit_monitor_writes_separate_outputs(tmp_path):
    plans = tmp_path / "v2_plans.jsonl"
    snapshots = tmp_path / "v2_snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    output_json = tmp_path / "v2_exit.json"
    output_md = tmp_path / "v2_exit.md"
    output_csv = tmp_path / "v2_exit.csv"
    write_jsonl(plans, [v2_plan()])
    write_json(corridor, {"rows": [quote(thermal_core_corridor_price=0.2)]})

    payload = run_thermal_core_yes_lp_v2_exit_monitor(
        plans_jsonl=plans,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["plans"] == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    assert "YES-LP v2 Exit Monitor" in output_md.read_text(encoding="utf-8")


def test_v2_exit_monitor_does_not_append_snapshots_without_v2_plans(tmp_path):
    plans = tmp_path / "empty_v2_plans.jsonl"
    snapshots = tmp_path / "v2_snapshots.jsonl"
    corridor = tmp_path / "corridor.json"
    plans.write_text("", encoding="utf-8")
    write_json(corridor, {"rows": [quote()]})

    payload = build_payload(
        plans_jsonl=plans,
        quote_snapshots_jsonl=snapshots,
        corridor_json=corridor,
        generated_at_utc="2026-05-25T10:20:00+00:00",
    )

    assert payload["summary"]["plans"] == 0
    assert payload["summary"]["quote_snapshots_appended"] == 0
    assert not snapshots.exists()
