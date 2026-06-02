from __future__ import annotations

import json
from pathlib import Path

from scripts import pre_peak_stall_upper_no_drilldown as drill


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def target_row(**overrides: object) -> dict:
    row = {
        "icao": "EPWA",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "city": "Warsaw",
    }
    row.update(overrides)
    return row


def test_drilldown_marks_manual_ready_as_review_only_without_forward_clean(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory.json"
    survival = tmp_path / "survival.json"
    ladder = tmp_path / "ladder.json"
    action = tmp_path / "action.json"
    manual = tmp_path / "manual.json"
    audit = tmp_path / "audit.json"
    pre = tmp_path / "pre.json"
    empty = {"rows": []}
    write_json(inventory, {"rows": [target_row(strategy_quality_status="manual_micro_candidate", strategy_score=400)]})
    write_json(survival, {"rows": [target_row(helicopters=8, died=1, survival_rate=0.88, quality_score=91)]})
    write_json(ladder, {"rows": [target_row(ladder="manual_micro_ready", score=95, sample_bucket_c=24, best_entry=0.12)]})
    write_json(action, {"rows": [target_row(action="manual_package_review", forward_status="missing_forward_signal", review_status="missing_forward_review_only")]})
    write_json(manual, empty)
    write_json(audit, {"summary": {"promotion_verdict": "eligible_for_operator_live_review", "promotion_reason": "sample ok"}, "rows": []})
    write_json(pre, empty)

    payload = drill.build_payload(
        strategy_inventory_json=inventory,
        survival_json=survival,
        money_ladder_json=ladder,
        money_action_json=action,
        manual_package_json=manual,
        promotion_audit_json=audit,
        pre_signal_json=pre,
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "manual_review_only"
    assert "missing_current_forward_clean" in row["blockers"]
    assert payload["summary"]["manual_review_only"] == 1
    assert payload["summary"]["money_allowed_by_this_report"] is False


def test_drilldown_marks_current_forward_clean_as_stake_ready_review(tmp_path: Path) -> None:
    inventory = tmp_path / "inventory.json"
    survival = tmp_path / "survival.json"
    ladder = tmp_path / "ladder.json"
    action = tmp_path / "action.json"
    manual = tmp_path / "manual.json"
    audit = tmp_path / "audit.json"
    pre = tmp_path / "pre.json"
    empty = {"rows": []}
    write_json(inventory, {"rows": [target_row(strategy_quality_status="manual_micro_candidate", strategy_score=400)]})
    write_json(survival, {"rows": [target_row(forward_clean=1, quality_score=100)]})
    write_json(ladder, {"rows": [target_row(ladder="manual_micro_ready", score=99, sample_bucket_c=24, best_entry=0.1)]})
    write_json(action, empty)
    write_json(
        manual,
        {
            "rows": [
                target_row(
                    bucket=24,
                    review_status="current_forward_clean_review",
                    recommended_stake_usd=1,
                    forward_status="forward_clean",
                    score=99,
                )
            ]
        },
    )
    write_json(audit, {"summary": {}, "rows": []})
    write_json(pre, empty)

    payload = drill.build_payload(
        strategy_inventory_json=inventory,
        survival_json=survival,
        money_ladder_json=ladder,
        money_action_json=action,
        manual_package_json=manual,
        promotion_audit_json=audit,
        pre_signal_json=pre,
    )

    row = payload["rows"][0]
    assert row["drilldown_status"] == "stake_ready_review"
    assert row["recommended_stake_usd"] == 1
    assert payload["summary"]["stake_ready_review"] == 1
