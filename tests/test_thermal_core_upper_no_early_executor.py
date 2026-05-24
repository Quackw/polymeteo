from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_early_executor import build_payload, run_thermal_core_upper_no_early_executor


def write_json(path: Path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def candidate(**kwargs):
    row = {
        "icao": "UUWW",
        "city": "Moscow",
        "local_date": "2026-05-24",
        "side": "NO",
        "bucket_c": 23,
        "market_unit": "C",
        "thermal_core_bucket_display": "23C",
        "actual_market_bucket": 21,
        "current_market_bucket": 21,
        "thermal_core_label": "post_peak_upper_NO",
        "candidate_side_price": 0.24,
        "candidate_no_price": 0.24,
        "price": 0.24,
        "candidate_yes_price": 0.76,
        "thermal_core_class": "post_peak_stall",
        "thermal_core_source_risk": "",
        "thermal_core_city_passport_status": "normal",
        "thermal_core_fresh_for_live": True,
        "thermal_core_actual_temp_age_min": 8,
        "thermal_core_points": 5,
        "polymarket_url": "https://polymarket.com/event/moscow",
    }
    row.update(kwargs)
    return row


def test_upper_no_early_executor_records_actionable_shadow_once(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    source_audit = tmp_path / "source_audit.json"
    state_json = tmp_path / "state.json"
    orders_jsonl = tmp_path / "orders.jsonl"
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"
    output_csv = tmp_path / "out.csv"
    sent: list[str] = []
    write_json(input_json, {"rows": [candidate()]})
    write_json(source_audit, {"rows": []})

    payload = run_thermal_core_upper_no_early_executor(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        early_orders_jsonl=orders_jsonl,
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    second = run_thermal_core_upper_no_early_executor(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        early_orders_jsonl=orders_jsonl,
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["actionable_shadow"] == 1
    assert payload["summary"]["early_orders_new"] == 1
    assert payload["early_orders"][0]["real_polymarket_order_sent"] is False
    assert payload["early_orders"][0]["entry_policy"] == "upper_bucket_no_lag_early_repricing"
    assert second["summary"]["early_orders_new"] == 0
    assert len(orders_jsonl.read_text(encoding="utf-8").splitlines()) == 1
    assert len(sent) == 1
    assert "Upper bucket NO early" in sent[0]


def test_upper_no_early_executor_blocks_non_upper_bucket(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(bucket_c=21, actual_market_bucket=21)]})

    payload = build_payload(input_json=input_json, state_json=state_json, alerts_enabled=False)

    assert payload["summary"]["actionable_shadow"] == 0
    assert "not_upper_bucket:21<=21" in payload["rows"][0]["early_executor_blockers"]


def test_upper_no_early_executor_blocks_price_above_cap(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(candidate_side_price=0.44, candidate_no_price=0.44, price=0.44)]})

    payload = build_payload(input_json=input_json, state_json=state_json, alerts_enabled=False)

    assert payload["summary"]["actionable_shadow"] == 0
    assert "candidate_no_above_early_cap:0.440>0.350" in payload["rows"][0]["early_executor_blockers"]


def test_upper_no_early_executor_blocks_hard_source_audit(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    source_audit = tmp_path / "source_audit.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(thermal_core_source_risk="")]})
    write_json(
        source_audit,
        {
            "rows": [
                {
                    "icao": "UUWW",
                    "status": "warning",
                    "source_grade": "C",
                    "issues": "source_conflict|preview_blocked",
                }
            ]
        },
    )

    payload = build_payload(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        alerts_enabled=False,
    )

    assert payload["summary"]["actionable_shadow"] == 0
    assert "source_audit_source_conflict" in payload["rows"][0]["early_executor_blockers"]
