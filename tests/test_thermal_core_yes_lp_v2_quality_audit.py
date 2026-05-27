from __future__ import annotations

import json

from scripts.thermal_core_yes_lp_v2_quality_audit import build_payload, run_thermal_core_yes_lp_v2_quality_audit


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def plan(slot: str, *, token: str = "yes-klga-80", icao: str = "KLGA", city: str = "NYC", entry: float = 0.465):
    return {
        "timestamp_utc": f"2026-05-27T{slot}:00+00:00",
        "plan_key": f"yes_lp_v2_shadow_lab|2026-05-26|{icao}|yes_lp_ladder_hot_repricing|80|{token}|2026-05-27T{slot}:00+00:00|0.45",
        "strategy": "yes_lp_ladder_hot_repricing",
        "research_band_verdict": "research_candidate_band",
        "icao": icao,
        "city": city,
        "local_date": "2026-05-26",
        "bucket_c": 80,
        "entry_price_band": 0.45,
        "entry_price": entry,
        "yes_token_id": token,
    }


def exit_row(plan_row, *, pnl: float, status: str = "target_hit"):
    return {
        "timestamp_utc": plan_row["timestamp_utc"],
        "plan_key": plan_row["plan_key"],
        "is_closed": True,
        "exit_status": status,
        "strategy": plan_row["strategy"],
        "research_band_verdict": plan_row["research_band_verdict"],
        "icao": plan_row["icao"],
        "city": plan_row["city"],
        "local_date": plan_row["local_date"],
        "bucket_c": plan_row["bucket_c"],
        "entry_price": plan_row["entry_price"],
        "paper_pnl_usd": pnl,
    }


def test_quality_audit_compares_all_slots_to_first_entry_only(tmp_path):
    first = plan("01:00")
    repeat = plan("01:30")
    other = plan("02:00", token="yes-rjtt-26", icao="RJTT", city="Tokyo")
    exit_json = tmp_path / "v2_exit.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    write_jsonl(plans_jsonl, [first, repeat, other])
    write_json(exit_json, {"rows": [exit_row(first, pnl=-0.2), exit_row(repeat, pnl=1.2), exit_row(other, pnl=0.7)]})

    payload = build_payload(v2_exit_json=exit_json, v2_plans_jsonl=plans_jsonl)

    summary = payload["summary"]
    assert summary["paper_pnl_usd"] == 1.7
    assert summary["first_entry_only_pnl_usd"] == 0.5
    assert summary["repeated_slots"] == 1
    assert summary["repeated_slot_pnl_usd"] == 1.2
    by_token = {row["yes_token_id"]: row for row in payload["token_rows"]}
    assert by_token["yes-klga-80"]["quality_verdict"] == "block_slot_spam"
    assert by_token["yes-klga-80"]["first_entry_pnl_usd"] == -0.2


def test_quality_audit_writes_city_and_token_outputs(tmp_path):
    first = plan("01:00")
    exit_json = tmp_path / "v2_exit.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    output_json = tmp_path / "quality.json"
    output_md = tmp_path / "quality.md"
    output_csv = tmp_path / "quality.csv"
    token_csv = tmp_path / "quality_tokens.csv"
    write_jsonl(plans_jsonl, [first])
    write_json(exit_json, {"rows": [exit_row(first, pnl=0.8)]})

    payload = run_thermal_core_yes_lp_v2_quality_audit(
        v2_exit_json=exit_json,
        v2_plans_jsonl=plans_jsonl,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        token_csv=token_csv,
    )

    assert payload["summary"]["plans"] == 1
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
    assert token_csv.exists()
