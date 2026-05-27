from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_printed_bucket_early_executor import build_payload, run_thermal_core_printed_bucket_early_executor


def write_json(path: Path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def candidate(**kwargs):
    row = {
        "icao": "LIMC",
        "city": "Milan",
        "local_date": "2026-05-24",
        "side": "YES",
        "bucket_c": 30,
        "market_unit": "C",
        "thermal_core_bucket_display": "30C",
        "actual_market_bucket": 30,
        "current_market_bucket": 30,
        "thermal_core_label": "printed_bucket_market_lag",
        "candidate_side_price": 0.33,
        "price": 0.33,
        "thermal_core_class": "post_peak_stall",
        "thermal_core_source_risk": "",
        "thermal_core_city_passport_status": "normal",
        "thermal_core_fresh_for_live": True,
        "thermal_core_actual_temp_age_min": 6,
        "thermal_core_points": 5,
        "yes_token_id": "yes-limc-30",
        "polymarket_url": "https://polymarket.com/event/milan",
    }
    row.update(kwargs)
    return row


def test_early_executor_records_actionable_printed_bucket_once(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    state_json = tmp_path / "state.json"
    source_audit = tmp_path / "source_audit.json"
    orders_jsonl = tmp_path / "orders.jsonl"
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"
    output_csv = tmp_path / "out.csv"
    sent: list[str] = []
    write_json(input_json, {"rows": [candidate()]})
    write_json(source_audit, {"rows": []})

    payload = run_thermal_core_printed_bucket_early_executor(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        early_orders_jsonl=orders_jsonl,
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    second = run_thermal_core_printed_bucket_early_executor(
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
    assert payload["early_orders"][0]["entry_policy"] == "printed_bucket_market_lag_early_repricing"
    assert payload["early_orders"][0]["yes_token_id"] == "yes-limc-30"
    assert second["summary"]["early_orders_new"] == 0
    assert len(orders_jsonl.read_text(encoding="utf-8").splitlines()) == 1
    assert len(sent) == 1
    assert "Printed bucket early" in sent[0]


def test_early_executor_blocks_unprinted_current_bucket(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    source_audit = tmp_path / "source_audit.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(current_market_bucket=29)]})
    write_json(source_audit, {"rows": []})

    payload = build_payload(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        alerts_enabled=False,
    )

    assert payload["summary"]["actionable_shadow"] == 0
    assert payload["rows"][0]["early_executor_decision"] == "blocked"
    assert "current_bucket_not_target" in payload["rows"][0]["early_executor_blockers"]


def test_early_executor_blocks_source_conflict(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    source_audit = tmp_path / "source_audit.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(thermal_core_source_risk="source_conflict")]})
    write_json(source_audit, {"rows": []})

    payload = build_payload(
        input_json=input_json,
        source_audit_json=source_audit,
        state_json=state_json,
        alerts_enabled=False,
    )

    assert payload["summary"]["actionable_shadow"] == 0
    assert "source_conflict" in payload["rows"][0]["early_executor_blockers"]


def test_early_executor_blocks_hard_source_audit_conflict(tmp_path: Path) -> None:
    input_json = tmp_path / "candidates.json"
    source_audit = tmp_path / "source_audit.json"
    state_json = tmp_path / "state.json"
    write_json(input_json, {"rows": [candidate(thermal_core_source_risk="")]})
    write_json(
        source_audit,
        {
            "rows": [
                {
                    "icao": "LIMC",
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
