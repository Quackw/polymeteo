from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_near_support_blocker_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_near_support_board_ranks_signal_state_row_without_side_effects(tmp_path, monkeypatch) -> None:
    paper = tmp_path / "paper.json"
    strict = tmp_path / "strict.json"
    go = tmp_path / "go.json"
    out_json = tmp_path / "near.json"
    out_md = tmp_path / "near.md"
    out_csv = tmp_path / "near.csv"

    write_json(
        paper,
        {
            "summary": {
                "rows": 4,
                "money_lane_strategies": ["pre_peak_stall_upper_NO"],
                "by_permission": {
                    "paper_blocked_by_signal_state": 1,
                    "paper_blocked_by_weather_brain": 1,
                    "paper_trial_weather_supported": 1,
                    "paper_observation_candidate": 1,
                },
                "by_diagnostic_blocker_class": {"timing": 1, "brain": 1},
                "paper_supported_rows": 0,
                "paper_soft_supported_rows": 0,
                "paper_trial_supported_rows": 1,
                "paper_money_lane_current_actionable_blocked_rows": 1,
                "paper_money_lane_current_timing_details": [
                    {
                        "icao": "EGLC",
                        "strategy": "pre_peak_stall_upper_NO",
                        "paper_timing_label": "too_early_preheat",
                    }
                ],
            },
            "rows": [
                {
                    "icao": "EGLC",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_outcome": "paper_pending_truth",
                    "effective_flow_blocker_class": "timing",
                    "control_primary_blocker_class": "timing_preheat_wait",
                    "strategy_bucket": 28,
                    "brain_primary_bucket": 27,
                },
                {
                    "icao": "EDDM",
                    "strategy": "yes_ladder_hot",
                    "paper_permission": "paper_blocked_by_weather_brain",
                    "paper_outcome": "paper_blocked_replay_would_lose",
                    "effective_flow_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "strategy_bucket": 19,
                    "brain_primary_bucket": 24,
                },
                {
                    "icao": "LFPG",
                    "strategy": "yes_ladder_hot",
                    "paper_permission": "paper_trial_weather_supported",
                    "paper_outcome": "paper_untrusted_price",
                    "effective_flow_blocker_class": "passed",
                    "diagnostic_blocker_reason_group": "passed",
                    "strategy_bucket": 19,
                    "brain_primary_bucket": 19,
                },
                {
                    "icao": "EPWA",
                    "strategy": "pre_peak_stall_upper_NO",
                    "paper_permission": "paper_observation_candidate",
                    "paper_outcome": "paper_pending_truth",
                    "effective_flow_blocker_class": "observation",
                    "diagnostic_blocker_reason_group": "paper_observation_bucket_alignment",
                    "strategy_bucket": 25,
                    "brain_primary_bucket": 28,
                },
            ],
        },
    )
    write_json(strict, {"summary": {"strict_paper_signal_candidates": 0}, "rows": []})
    write_json(go, {"summary": {"go_no_go_verdict": "wait_supported_rows"}, "rows": []})
    monkeypatch.setattr(board, "PAPER_JSON", paper)
    monkeypatch.setattr(board, "STRICT_JSON", strict)
    monkeypatch.setattr(board, "GO_NO_GO_JSON", go)
    monkeypatch.setattr(board, "OUTPUT_JSON", out_json)
    monkeypatch.setattr(board, "OUTPUT_MD", out_md)
    monkeypatch.setattr(board, "OUTPUT_CSV", out_csv)

    payload = board.build_payload()
    board.write_outputs(payload)

    assert payload["read_only"] is True
    assert payload["paper_only"] is True
    assert payload["orders_sent"] == 0
    assert payload["telegram_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert payload["trading_logic_changed"] is False
    assert payload["summary"]["supported_rows_all"] == 0
    assert payload["summary"]["strict_supported_rows"] == 0
    assert payload["summary"]["soft_supported_rows"] == 0
    assert payload["summary"]["trial_supported_rows"] == 1
    assert payload["summary"]["trial_supported_rows_excluded_from_support"] == 1
    assert payload["summary"]["observation_candidate_rows"] == 1
    assert payload["summary"]["observation_candidate_rows_excluded_from_support"] == 1
    assert payload["summary"]["blocked_rows"] == 2
    assert payload["summary"]["money_lane_current_timing_icaos"] == ["EGLC"]
    assert payload["summary"]["safe_paper_only_levers"][0].startswith("paper_only_wait_for_entry_window:EGLC")
    assert payload["rows"][0]["icao"] == "EGLC"
    assert payload["rows"][0]["primary_blocker"] == "timing_preheat_wait"
    assert all(row["icao"] != "LFPG" for row in payload["rows"])
    assert all(row["icao"] != "EPWA" for row in payload["rows"])
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
