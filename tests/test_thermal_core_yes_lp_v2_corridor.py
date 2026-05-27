from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_v2_corridor import build_payload, run_thermal_core_yes_lp_v2_corridor


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def simulator_row(**kwargs):
    row = {
        "timestamp_utc": "2026-05-27T10:00:00+00:00",
        "plan_key": "2026-05-27|LFPG|yes_lp_ladder_hot_repricing|30|yes-lfpg-30|2026-05-27T10:00:00+00:00|0.45",
        "entry_price_band": 0.45,
        "permission": "frozen_subtype",
        "strategy": "yes_lp_ladder_hot_repricing",
        "promotion_class": "yes_ladder_hot",
        "icao": "LFPG",
        "city": "Paris",
        "local_date": "2026-05-27",
        "bucket_c": 30,
        "entry_price": 0.47,
        "target_exit_price": 0.8,
        "stop_price": 0.212,
        "max_hold_minutes": 60,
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
                "closed": 44,
                "wins": 24,
                "losses_or_flat": 20,
                "win_rate_closed": 0.5455,
                "paper_pnl_usd": 1.1698,
                "median_return_pct": 21.38,
            },
            {
                "strategy": "yes_lp_ladder_hot_repricing",
                "entry_price_band": 0.50,
                "band_verdict": "research_candidate_band",
                "closed": 17,
                "wins": 15,
                "losses_or_flat": 2,
                "win_rate_closed": 0.8824,
                "paper_pnl_usd": 7.1796,
                "median_return_pct": 55.77,
            },
            {
                "strategy": "yes_lp_printed_bucket_market_lag_repricing",
                "entry_price_band": 0.20,
                "band_verdict": "research_candidate_band",
                "closed": 21,
                "wins": 16,
                "losses_or_flat": 5,
                "win_rate_closed": 0.7619,
                "paper_pnl_usd": 6.2169,
                "median_return_pct": 42.86,
            },
        ]
    }


def test_v2_corridor_passes_ladder_hot_045_candidate(tmp_path):
    simulator_json = tmp_path / "sim.json"
    subtype_json = tmp_path / "audit.json"
    ledger = tmp_path / "v2.jsonl"
    write_json(simulator_json, {"rows": [simulator_row()]})
    write_json(subtype_json, audit_payload())
    write_jsonl(ledger, [])

    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_plans_jsonl=ledger,
        generated_at_utc="2026-05-27T11:00:00+00:00",
    )

    assert payload["summary"]["pass_v2_shadow"] == 1
    row = payload["rows"][0]
    assert row["v2_corridor_decision"] == "pass_v2_shadow"
    assert row["research_band_verdict"] == "research_candidate_band"


def test_v2_corridor_blocks_printed_bucket_and_duplicate_existing_plan(tmp_path):
    simulator_json = tmp_path / "sim.json"
    subtype_json = tmp_path / "audit.json"
    ledger = tmp_path / "v2.jsonl"
    write_json(
        simulator_json,
        {
            "rows": [
                simulator_row(
                    strategy="yes_lp_printed_bucket_market_lag_repricing",
                    promotion_class="printed_bucket_market_lag",
                    entry_price_band=0.20,
                    entry_price=0.21,
                    icao="KAUS",
                    bucket_c=88,
                    yes_token_id="yes-kaus-88",
                ),
                simulator_row(plan_key="duplicate-source"),
            ]
        },
    )
    write_json(subtype_json, audit_payload())
    write_jsonl(
        ledger,
        [
            {
                "local_date": "2026-05-27",
                "icao": "LFPG",
                "bucket_c": 30,
                "yes_token_id": "yes-lfpg-30",
            }
        ],
    )

    payload = build_payload(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_plans_jsonl=ledger,
        generated_at_utc="2026-05-27T11:00:00+00:00",
    )

    assert payload["summary"]["pass_v2_shadow"] == 0
    assert payload["summary"]["by_blocker"]["paused_negative_v2_pnl"] == 1
    assert payload["summary"]["by_blocker"]["duplicate_existing_v2_plan"] == 1


def test_v2_corridor_writes_outputs(tmp_path):
    simulator_json = tmp_path / "sim.json"
    subtype_json = tmp_path / "audit.json"
    ledger = tmp_path / "v2.jsonl"
    output_json = tmp_path / "corridor.json"
    output_md = tmp_path / "corridor.md"
    output_csv = tmp_path / "corridor.csv"
    write_json(simulator_json, {"rows": [simulator_row()]})
    write_json(subtype_json, audit_payload())
    write_jsonl(ledger, [])

    payload = run_thermal_core_yes_lp_v2_corridor(
        simulator_json=simulator_json,
        subtype_audit_json=subtype_json,
        v2_plans_jsonl=ledger,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["pass_v2_shadow"] == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
