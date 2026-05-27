from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_v2_shadow_lab import build_payload, run_thermal_core_yes_lp_v2_shadow_lab


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def simulator_row(**kwargs):
    row = {
        "timestamp_utc": "2026-05-25T10:00:00+00:00",
        "plan_key": "2026-05-25|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30|2026-05-25T10:00:00+00:00|0.45",
        "base_plan_key": "2026-05-25|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30",
        "entry_snapshot_slot_utc": "2026-05-25T10:00:00+00:00",
        "entry_price_band": 0.45,
        "permission": "frozen_subtype",
        "reason": "YES-LP subtype frozen by audit: dead_keep_shadow",
        "strategy": "yes_lp_ladder_hot_repricing",
        "promotion_class": "yes_ladder_hot",
        "entry_policy": "yes_ladder_hot_yes_lp_repricing",
        "evidence_lane": "yes_lp_exit_monitor",
        "icao": "LFPG",
        "city": "Paris",
        "local_date": "2026-05-25",
        "side": "YES",
        "bucket_c": 30,
        "market_unit": "C",
        "entry_price": 0.47,
        "target_exit_price": 0.94,
        "stop_price": 0.212,
        "max_hold_minutes": 60,
        "stake_usd": 1.0,
        "simulated_shares": 2.1277,
        "exit_rule": "exit_on_market_reprice_or_timeout_ladder",
        "yes_token_id": "yes-lfpg-30",
    }
    row.update(kwargs)
    return row


def audit_payload():
    return {
        "research_candidate_bands": [
            {
                "strategy": "yes_lp_ladder_hot_repricing",
                "entry_price_band": 0.45,
                "band_verdict": "research_candidate_band",
                "band_reason": "positive band; collect in isolated v2 shadow-lab only",
                "closed": 43,
                "wins": 23,
                "losses_or_flat": 20,
                "pending": 1,
                "win_rate_closed": 0.5349,
                "paper_pnl_usd": 6.2658,
                "median_return_pct": 108.12,
            }
        ]
    }


def test_v2_shadow_lab_admits_research_band_from_frozen_yes_lp(tmp_path):
    simulator_json = tmp_path / "yes_lp.json"
    subtype_json = tmp_path / "subtype.json"
    write_json(simulator_json, {"rows": [simulator_row()]})
    write_json(subtype_json, audit_payload())

    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_corridor_json=None,
        generated_at_utc="2026-05-25T11:00:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["summary"]["research_candidate_bands"] == 1
    assert payload["summary"]["v2_shadow_entries"] == 1
    assert payload["summary"]["new_v2_shadow_plans"] == 1
    row = payload["appendable_v2_shadow_plans"][0]
    assert row["permission"] == "v2_shadow_entry"
    assert row["source_yes_lp_permission"] == "frozen_subtype"
    assert row["research_band_verdict"] == "research_candidate_band"
    assert row["paper_only"] is True
    assert row["real_polymarket_order_sent"] is False
    assert row["live_flags_changed"] is False
    assert row["plan_key"].startswith("yes_lp_v2_shadow_lab|")


def test_v2_shadow_lab_skips_non_candidate_band_and_cross_lane_duplicate(tmp_path):
    simulator_json = tmp_path / "yes_lp.json"
    subtype_json = tmp_path / "subtype.json"
    write_json(
        simulator_json,
        {
            "rows": [
                simulator_row(entry_price_band=0.25, entry_price=0.26),
                simulator_row(
                    plan_key="dup-source",
                    entry_price_band=0.45,
                    permission="deduped_cross_lane",
                ),
            ]
        },
    )
    write_json(subtype_json, audit_payload())

    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_corridor_json=None,
        generated_at_utc="2026-05-25T11:00:00+00:00",
        state={"plan_keys": []},
    )

    assert payload["summary"]["new_v2_shadow_plans"] == 0
    assert payload["summary"]["by_permission"] == {
        "skip_not_research_band": 1,
        "skip_cross_lane_duplicate": 1,
    }


def test_v2_shadow_lab_persists_to_separate_ledger_and_is_idempotent(tmp_path):
    simulator_json = tmp_path / "yes_lp.json"
    subtype_json = tmp_path / "subtype.json"
    output_json = tmp_path / "v2.json"
    output_md = tmp_path / "v2.md"
    output_csv = tmp_path / "v2.csv"
    ledger = tmp_path / "thermal_core_yes_lp_v2_shadow_lab_plans.jsonl"
    state_json = tmp_path / "thermal_core_yes_lp_v2_shadow_lab_state.json"
    write_json(simulator_json, {"rows": [simulator_row()]})
    write_json(subtype_json, audit_payload())

    first = run_thermal_core_yes_lp_v2_shadow_lab(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_corridor_json=None,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        v2_plans_jsonl=ledger,
        state_json=state_json,
    )
    second = run_thermal_core_yes_lp_v2_shadow_lab(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_corridor_json=None,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        v2_plans_jsonl=ledger,
        state_json=state_json,
    )

    assert first["summary"]["new_v2_shadow_plans"] == 1
    assert second["summary"]["new_v2_shadow_plans"] == 0
    assert len(ledger.read_text(encoding="utf-8").splitlines()) == 1
    assert "YES-LP v2 Shadow Lab" in output_md.read_text(encoding="utf-8")


def test_v2_shadow_lab_respects_corridor_block(tmp_path):
    simulator_json = tmp_path / "yes_lp.json"
    subtype_json = tmp_path / "subtype.json"
    corridor_json = tmp_path / "corridor.json"
    write_json(simulator_json, {"rows": [simulator_row()]})
    write_json(subtype_json, audit_payload())
    write_json(
        corridor_json,
        {
            "rows": [
                {
                    "source_plan_key": simulator_row()["plan_key"],
                    "v2_corridor_decision": "block_v2_shadow",
                    "v2_corridor_reason": "duplicate_existing_v2_plan",
                    "v2_corridor_blockers": ["duplicate_existing_v2_plan"],
                }
            ]
        },
    )

    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_corridor_json=corridor_json,
        generated_at_utc="2026-05-25T11:00:00+00:00",
        state={"plan_keys": []},
    )

    row = payload["rows"][0]
    assert row["permission"] == "corridor_blocked"
    assert row["v2_corridor_decision"] == "block_v2_shadow"
    assert payload["summary"]["new_v2_shadow_plans"] == 0
