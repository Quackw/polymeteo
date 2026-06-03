from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_money_lane_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(tmp_path: Path, *, strategy_groups: list[dict], inventory_rows: list[dict] | None = None, task_rows: list[dict] | None = None) -> dict:
    pnl = tmp_path / "pnl.json"
    inv = tmp_path / "inventory.json"
    tasks = tmp_path / "tasks.json"
    write_json(pnl, {"strategy_groups": strategy_groups})
    write_json(inv, {"rows": inventory_rows or []})
    write_json(tasks, {"rows": task_rows or []})
    return board.build_payload(
        pnl_json=pnl,
        inventory_json=inv,
        task_json=tasks,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )


def test_profitable_connected_strategy_goes_to_money_candidate_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy_groups=[
            {
                "name": "pre_peak_stall_upper_NO",
                "closed": 100,
                "wins": 70,
                "losses": 30,
                "win_rate": 0.7,
                "paper_pnl_usd": 50.0,
                "roi_on_stake": 0.5,
            }
        ],
        inventory_rows=[{"strategy": "pre_peak_stall_upper_NO", "strategy_quality_status": "paper_rehearsal"}],
    )

    row = payload["rows"][0]
    assert row["lane"] == "money_candidate_lane"
    assert payload["summary"]["money_candidate_strategies"] == ["pre_peak_stall_upper_NO"]
    assert payload["money_allowed_by_this_report"] is False


def test_negative_strategy_goes_to_quarantine_research_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy_groups=[
            {
                "name": "yes_ladder_hot",
                "closed": 50,
                "wins": 5,
                "losses": 45,
                "win_rate": 0.1,
                "paper_pnl_usd": -40.0,
                "roi_on_stake": -0.8,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lane"] == "quarantine_research_lane"
    assert "negative_paper_pnl_or_low_win_rate" in row["blockers"]
    assert payload["summary"]["quarantine_research_strategies"] == ["yes_ladder_hot"]


def test_small_sample_strategy_stays_in_paper_learning(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy_groups=[
            {
                "name": "new_shape",
                "closed": 3,
                "wins": 3,
                "losses": 0,
                "win_rate": 1.0,
                "paper_pnl_usd": 3.0,
                "roi_on_stake": 1.0,
            }
        ],
    )

    assert payload["rows"][0]["lane"] == "paper_learning_lane"
    assert payload["summary"]["money_candidate_strategies"] == []
