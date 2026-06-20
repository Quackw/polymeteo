from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_window_blocker_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_strict_window_blocker_board_classifies_open_window_blockers(tmp_path, monkeypatch) -> None:
    strict = tmp_path / "strict.json"
    observer = tmp_path / "observer.json"
    out_json = tmp_path / "strict_window_blockers.json"
    out_md = tmp_path / "strict_window_blockers.md"
    out_csv = tmp_path / "strict_window_blockers.csv"

    write_json(
        strict,
        {
            "summary": {
                "rows": 3,
                "strict_paper_signal_candidates": 0,
                "telegram_auto_send_allowed_by_this_board": False,
            },
            "rows": [
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "city_timing_status": "entry_window",
                    "paper_permission": "paper_watch_only_brain_uncertain",
                    "paper_outcome": "paper_pending_truth",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "watch_only_brain_uncertain",
                    "effective_flow_blocker_class": "non_actionable_repair_focus_decision",
                    "timing_allowed_failure_class": "core_probability_too_low",
                    "timing_allowed_core_repair_class": "core_probability_repair_needed",
                    "post_timing_primary_blocker_class": "model_quality_probability_surface",
                    "price_context_repair_class": "ok",
                    "preflip_model_quality_only": True,
                },
                {
                    "icao": "OPKC",
                    "city": "Karachi",
                    "local_date": "2026-06-20",
                    "strategy": "printed_bucket_market_lag_v2",
                    "city_timing_status": "entry_window",
                    "paper_permission": "paper_blocked_by_weather_brain",
                    "paper_outcome": "paper_pending_truth",
                    "diagnostic_blocker_class": "brain",
                    "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                    "effective_flow_blocker_class": "non_actionable_research_strategy",
                    "timing_allowed_failure_class": "strategy_not_selected_by_preflip_alignment",
                    "timing_allowed_core_repair_class": "core_probability_repair_needed",
                    "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                },
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "local_date": "2026-06-20",
                    "strategy": "pre_peak_stall_upper_NO",
                    "city_timing_status": "sniper_window_watch",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_outcome": "paper_pending_truth",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_reason_group": "timing_watch_only:cancelled",
                    "effective_flow_blocker_class": "non_actionable_repair_focus_decision",
                    "post_timing_primary_blocker_class": "model_quality_core_probability_fragile_after_window",
                    "price_context_repair_class": "ok",
                },
                {
                    "icao": "WMKK",
                    "city": "Kuala Lumpur",
                    "local_date": "2026-06-08",
                    "strategy": "confirmed_bucket_lag",
                    "city_timing_status": "entry_window",
                    "paper_permission": "paper_trial_weather_supported",
                    "paper_outcome": "paper_win",
                    "diagnostic_blocker_class": "passed",
                    "effective_flow_blocker_class": "historical_local_date",
                    "price_context_repair_class": "ok",
                },
            ],
        },
    )
    write_json(
        observer,
        {
            "status": "entry_window_open_but_blocked",
            "entry_window_rows": 2,
            "active_entry_rows": 2,
        },
    )
    monkeypatch.setattr(board, "STRICT_JSON", strict)
    monkeypatch.setattr(board, "OBSERVER_JSON", observer)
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
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert payload["summary"]["current_window_rows"] == 3
    assert payload["summary"]["historical_window_rows_excluded"] == 1
    assert payload["summary"]["actual_entry_window_rows"] == 2
    assert payload["summary"]["by_actual_entry_blocker_class"] == {
        "probability_surface_quality": 1,
        "strategy_not_selected": 1,
    }
    assert payload["rows"][0]["window_blocker_class"] == "probability_surface_quality"
    assert payload["rows"][1]["window_blocker_class"] == "strategy_not_selected"
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
