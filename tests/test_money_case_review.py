import json
from pathlib import Path

from scripts.money_case_review import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_case_review_blocks_after_fact_winner(tmp_path: Path) -> None:
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    ladder = tmp_path / "ladder.json"
    money = tmp_path / "money.json"
    align = tmp_path / "align.json"
    queue = tmp_path / "queue.json"
    row = {
        "icao": "WSSS",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket": 34,
        "current_price": 0.99,
        "recent_move": 0.78,
        "verdict": "blocked_pre_helicopter",
        "blockers": ["after_fact_price:0.990>=0.80"],
    }
    write_json(pre, {"rows": [row]})
    write_json(forward, {"rows": [{**row, "monitor_status": "too_late_after_fact"}]})
    write_json(ladder, {"rows": [{**row, "drilldown_status": "fair_block_late_price"}]})
    write_json(money, {"rows": []})
    write_json(align, {"rows": [{**row, "alignment": "late_or_after_fact"}]})
    write_json(queue, {"rows": [{"icao": "WSSS", "entry_price": 0.2, "outcome": "helicopter"}]})

    payload = build_payload(
        targets=["WSSS"],
        pre_helicopter_json=pre,
        forward_monitor_json=forward,
        ladder_drilldown_json=ladder,
        money_blocker_json=money,
        core_alignment_json=align,
        queue_json=queue,
    )

    assert payload["summary"]["manual_micro_package_count"] == 0
    assert payload["rows"][0]["case_verdict"] == "too_late_after_fact"
    assert payload["rows"][0]["money_allowed_by_this_report"] is False


def test_case_review_marks_fresh_lift_as_manual_review_only(tmp_path: Path) -> None:
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    ladder = tmp_path / "ladder.json"
    money = tmp_path / "money.json"
    align = tmp_path / "align.json"
    queue = tmp_path / "queue.json"
    row = {
        "icao": "TEST",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket": 24,
        "current_price": 0.18,
        "recent_move": 0.09,
        "verdict": "blocked_pre_helicopter",
        "blockers": [],
    }
    write_json(pre, {"rows": [row]})
    write_json(forward, {"rows": [{**row, "monitor_status": "partial_lift_watch"}]})
    write_json(ladder, {"rows": [{**row, "drilldown_status": "candidate_needs_core_strategy_review"}]})
    write_json(money, {"rows": []})
    write_json(align, {"rows": [{**row, "alignment": "core_strategy_aligned", "core_probability": 0.42}]})
    write_json(queue, {"rows": [{"icao": "TEST", "entry_price": 0.18, "outcome": "developing_or_partial"}]})

    payload = build_payload(
        targets=["TEST"],
        pre_helicopter_json=pre,
        forward_monitor_json=forward,
        ladder_drilldown_json=ladder,
        money_blocker_json=money,
        core_alignment_json=align,
        queue_json=queue,
    )

    assert payload["summary"]["manual_micro_package_count"] == 1
    assert payload["rows"][0]["case_verdict"] == "fresh_candidate_review"
    assert payload["rows"][0]["money_allowed_by_this_report"] is False


def test_case_review_names_forward_clean_expensive_entry(tmp_path: Path) -> None:
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    ladder = tmp_path / "ladder.json"
    money = tmp_path / "money.json"
    align = tmp_path / "align.json"
    queue = tmp_path / "queue.json"
    row = {
        "icao": "RKPK",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket": 24,
        "current_price": 0.41,
        "recent_move": 0.155,
        "verdict": "blocked_pre_helicopter",
        "blockers": ["price_too_high:0.410>0.35"],
    }
    write_json(pre, {"rows": [row]})
    write_json(forward, {"rows": [{**row, "monitor_status": "forward_clean_candidate"}]})
    write_json(ladder, {"rows": [{**row, "drilldown_status": "fair_block_entry_too_high"}]})
    write_json(money, {"rows": []})
    write_json(align, {"rows": [{**row, "alignment": "core_strategy_aligned", "core_probability": 0.41}]})
    write_json(queue, {"rows": [{"icao": "RKPK", "entry_price": 0.09, "outcome": "helicopter"}]})

    payload = build_payload(
        targets=["RKPK"],
        pre_helicopter_json=pre,
        forward_monitor_json=forward,
        ladder_drilldown_json=ladder,
        money_blocker_json=money,
        core_alignment_json=align,
        queue_json=queue,
    )

    assert payload["summary"]["manual_micro_package_count"] == 0
    assert payload["rows"][0]["case_verdict"] == "forward_clean_but_entry_too_high"
    assert payload["rows"][0]["next_action"].startswith("do not chase")
