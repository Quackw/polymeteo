from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_paper_outcome_watcher as watcher


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_refresh_commands_use_truth_input_change_gate() -> None:
    commands = [" ".join(command) for command in watcher.REFRESH_COMMANDS]

    assert (
        "python3 scripts/run_weather_brain_truth_audit_if_inputs_changed.py "
        "--audit scripts/weather_brain_truth_audit.py"
    ) in commands
    assert "python3 scripts/weather_brain_truth_audit.py" not in commands


def test_watcher_reports_own_supported_closeout_counts(tmp_path: Path, monkeypatch) -> None:
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    go = tmp_path / "go.json"
    state = tmp_path / "state.json"
    log = tmp_path / "watcher.jsonl"

    monkeypatch.setattr(watcher, "PAPER_JSON", paper)
    monkeypatch.setattr(watcher, "STRICT_JSON", strict)
    monkeypatch.setattr(watcher, "GO_JSON", go)
    monkeypatch.setattr(watcher, "STATE_JSON", state)
    monkeypatch.setattr(watcher, "LOG_JSONL", log)

    write_json(
        paper,
        {
            "generated_at_utc": "2026-06-21T20:33:52+00:00",
            "summary": {
                "rows": 1,
                "trial_supported_rows": 1,
                "paper_trial_closed_rows": 1,
                "paper_trial_pending_truth_rows": 0,
                "paper_trial_wins": 0,
                "paper_trial_losses": 1,
                "paper_trial_pnl_usd": -1.0,
                "paper_wins": 0,
                "paper_losses": 0,
                "paper_pnl_usd": 0,
            },
            "rows": [
                {
                    "icao": "UUWW",
                    "local_date": "2026-06-08",
                    "strategy": "yes_ladder_hot",
                    "side": "YES",
                    "strategy_bucket": 25,
                    "entry_price": 0.43,
                    "paper_trial_reason": "paper_trial_yes_ladder_hot_watch",
                    "paper_permission": "paper_trial_weather_supported",
                    "paper_outcome": "paper_loss",
                    "paper_pnl_usd": -1.0,
                }
            ],
        },
    )
    write_json(strict, {"summary": {"strict_paper_signal_candidates": 0}})
    write_json(
        go,
        {
            "summary": {
                "supported_closed_rows": 0,
                "supported_pending_truth_rows": 0,
                "supported_pnl_usd": 0,
                "research_supported_closed_rows": 0,
                "research_supported_pending_truth_rows": 0,
                "counter_reconciliation_status": "no_money_lane_supported_rows_yet",
                "go_no_go_verdict": "wait_supported_rows",
                "stage": "collecting_supported_rows",
            }
        },
    )

    payload = watcher.build_payload([])
    summary = payload["summary"]

    assert summary["supported_closed_rows"] == 1
    assert summary["trial_closed_rows"] == 1
    assert summary["paper_trial_wins"] == 0
    assert summary["paper_trial_losses"] == 1
    assert summary["paper_trial_pnl_usd"] == -1.0
    assert summary["watcher_supported_wins"] == 0
    assert summary["watcher_supported_losses"] == 1
    assert summary["watcher_supported_pnl_usd"] == -1.0
    assert summary["newly_closed_icaos"] == ["UUWW"]
    assert summary["newly_closed_strategies"] == ["yes_ladder_hot"]
    assert summary["newly_closed_min_entry_price"] == 0.43
    assert summary["newly_closed_max_entry_price"] == 0.43
    assert summary["paper_losses"] == 0
    assert summary["money_lane_supported_closed_rows"] == 0
    assert payload["newly_closed"][0]["icao"] == "UUWW"
