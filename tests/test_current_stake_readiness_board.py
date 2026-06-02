from __future__ import annotations

import json
from pathlib import Path

from scripts.current_stake_readiness_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def action_row(icao: str = "EPWA", *, forward_status: str = "missing_forward_signal", stake: int = 0) -> dict:
    return {
        "action": "manual_package_review",
        "icao": icao,
        "city": "Test City",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket": 20,
        "score": 90,
        "entry_reference": 0.11,
        "paper_pnl_usd": 7.0,
        "recommended_stake_usd": stake,
        "review_status": "current_forward_clean_review" if forward_status == "forward_clean" else "missing_forward_review_only",
        "forward_status": forward_status,
        "blockers": [] if forward_status == "forward_clean" else ["missing_current_pre_helicopter_signal"],
    }


def test_current_stake_board_marks_current_forward_clean_as_stake_ready(tmp_path: Path) -> None:
    money = tmp_path / "money.json"
    package = tmp_path / "package.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    survival = tmp_path / "survival.json"
    write_json(money, {"rows": [action_row("EPWA", forward_status="forward_clean", stake=1)]})
    write_json(package, {"rows": []})
    write_json(pre, {"rows": [{"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "verdict": "pre_helicopter_rehearsal_candidate", "priority": "urgent"}]})
    write_json(forward, {"rows": [{"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "status": "forward_clean"}]})
    write_json(survival, {"rows": []})

    payload = build_payload(money_action_json=money, manual_package_json=package, pre_json=pre, forward_json=forward, survival_json=survival)

    assert payload["summary"]["stake_ready_review"] == 1
    assert payload["rows"][0]["readiness_status"] == "stake_ready_review"
    assert payload["rows"][0]["recommended_stake_usd"] == 1


def test_current_stake_board_marks_manual_after_fact_as_review_only(tmp_path: Path) -> None:
    money = tmp_path / "money.json"
    package = tmp_path / "package.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    survival = tmp_path / "survival.json"
    row = action_row("NZWN", forward_status="late_after_fact", stake=0)
    row["review_status"] = "after_fact_review_only"
    row["blockers"] = ["forward:after_fact_price:1.000>=0.80"]
    write_json(money, {"rows": [row]})
    write_json(package, {"rows": [{"icao": "NZWN", "strategy": "printed_bucket_market_lag_v2", "side": "YES"}]})
    write_json(pre, {"rows": []})
    write_json(forward, {"rows": [{"icao": "NZWN", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "status": "late_after_fact"}]})
    write_json(survival, {"rows": []})

    payload = build_payload(money_action_json=money, manual_package_json=package, pre_json=pre, forward_json=forward, survival_json=survival)

    assert payload["summary"]["stake_ready_review"] == 0
    assert payload["summary"]["review_only"] == 1
    assert payload["rows"][0]["readiness_status"] == "review_only_after_fact_or_history"
    assert payload["rows"][0]["recommended_stake_usd"] == 0


def test_current_stake_board_marks_current_pre_signal_as_near_stake(tmp_path: Path) -> None:
    money = tmp_path / "money.json"
    package = tmp_path / "package.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    survival = tmp_path / "survival.json"
    wait = action_row("RKSI", forward_status="forward_blocked", stake=0)
    wait["action"] = "wait_forward_signal"
    wait["review_status"] = "not_manual_review"
    write_json(money, {"rows": [wait]})
    write_json(package, {"rows": []})
    write_json(
        pre,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                    "priority": "urgent",
                    "score": 82,
                    "current_price": 0.0005,
                }
            ]
        },
    )
    write_json(forward, {"rows": [{"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "status": "forward_blocked"}]})
    write_json(survival, {"rows": []})

    payload = build_payload(money_action_json=money, manual_package_json=package, pre_json=pre, forward_json=forward, survival_json=survival)

    assert payload["summary"]["near_stake_watch"] == 1
    assert payload["rows"][0]["readiness_status"] == "near_stake_watch"
    assert payload["rows"][0]["recommended_stake_usd"] == 0
