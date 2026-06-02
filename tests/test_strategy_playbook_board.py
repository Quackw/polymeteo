from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_playbook_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    money_rows: list[dict] | None = None,
    task_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
    tightening_rows: list[dict] | None = None,
    drilldown_rows: list[dict] | None = None,
    noise_summary: dict | None = None,
) -> dict:
    money = tmp_path / "money.json"
    tasks = tmp_path / "tasks.json"
    forward = tmp_path / "forward.json"
    tightening = tmp_path / "tightening.json"
    drilldown = tmp_path / "drilldown.json"
    noise = tmp_path / "noise.json"
    write_json(money, {"rows": money_rows or []})
    write_json(tasks, {"rows": task_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    write_json(tightening, {"rows": tightening_rows or []})
    write_json(drilldown, {"rows": drilldown_rows or []})
    write_json(noise, {"summary": noise_summary or {}, "rows": []})
    return board.build_payload(
        money_readiness_json=money,
        task_json=tasks,
        forward_monitor_json=forward,
        tightening_json=tightening,
        pre_peak_drilldown_json=drilldown,
        printed_noise_json=noise,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def by_strategy(payload: dict, strategy: str) -> dict:
    return next(row for row in payload["rows"] if row["strategy"] == strategy)


def test_printed_playbook_defines_yes_bucket_lag_rules(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        money_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "icao": "RCSS",
                "city": "Taipei",
                "side": "YES",
                "bucket": 31,
                "strategy_money_status": "manual_review_with_blockers",
                "strategy_money_score": 640,
                "entry_reference": 0.18,
                "strategy_money_blockers": ["missing_current_forward_clean"],
            }
        ],
        tightening_rows=[
            {
                "strategy": "printed_bucket_market_lag_v2",
                "priority": "P0",
                "tightening_action": "tighten_late_price",
                "icao": "KHOU",
                "side": "YES",
                "bucket": 90,
                "recommended_rule": "require current_price < 0.80 and reject after-fact repricing",
            }
        ],
    )

    playbook = by_strategy(payload, "printed_bucket_market_lag_v2")
    assert playbook["side"] == "YES"
    assert "Exact bucket YES" in playbook["what_we_buy"]
    assert any("reject after-fact >=0.80" in rule for rule in playbook["entry_rules"])
    assert any("Do not buy after-fact price >=0.80" in rule for rule in playbook["do_not_trade_rules"])
    assert "current forward-clean" in playbook["manual_micro_condition"]
    assert playbook["money_allowed_by_this_report"] is False


def test_pre_peak_playbook_defines_upper_no_stall_rules(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        drilldown_rows=[
            {
                "strategy": "pre_peak_stall_upper_NO",
                "icao": "NZWN",
                "city": "Wellington",
                "side": "NO",
                "bucket": 19,
                "drilldown_status": "manual_review_only",
                "drilldown_score": 520,
                "entry_reference": 0.22,
                "blockers": ["missing_current_forward_clean"],
            }
        ],
    )

    playbook = by_strategy(payload, "pre_peak_stall_upper_NO")
    assert playbook["side"] == "NO"
    assert "Upper bucket NO" in playbook["what_we_buy"]
    assert any("stalling" in rule for rule in playbook["entry_rules"])
    assert any("accelerating" in rule for rule in playbook["do_not_trade_rules"])
    assert "stake_ready_review" in playbook["manual_micro_condition"]
    assert playbook["live_flags_changed"] is False


def test_playbook_board_keeps_auto_micro_closed(tmp_path: Path) -> None:
    payload = build(tmp_path)

    assert payload["summary"]["playbooks"] == 2
    assert payload["summary"]["auto_micro_allowed"] == 0
    assert payload["money_allowed_by_this_report"] is False
    assert {row["strategy"] for row in payload["rows"]} == {
        "printed_bucket_market_lag_v2",
        "pre_peak_stall_upper_NO",
    }
