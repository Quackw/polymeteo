import json
from pathlib import Path

from scripts import weather_brain_no_entry_pnl_frontier_board as board


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def no_row(**overrides: object) -> dict:
    row = {
        "icao": "KSEA",
        "city": "Seattle",
        "local_date": "2026-06-27",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 68,
        "entry_price": 0.5,
        "entry_price_defaulted": True,
        "paper_permission": "paper_blocked_by_signal_state",
        "paper_outcome": "paper_pending_truth",
        "paper_timing_label": "too_early_preheat",
        "preflip_signal_status": "cancelled",
        "raw_preflip_signal_status": "cancelled",
        "conveyor_status": "watch_next_window",
        "conveyor_reason": "timing_too_early_preheat:cancelled",
        "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
        "weather_brain_gate": "strategy_contradicts_weather_brain",
        "brain_verdict": "brain_uncertain",
    }
    row.update(overrides)
    return row


def test_no_entry_frontier_explains_missing_paper_entry(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    no_conveyor = tmp_path / "no_conveyor.json"
    fate = tmp_path / "fate.json"
    strict = tmp_path / "strict.json"
    go = tmp_path / "go.json"
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"
    out_csv = tmp_path / "out.csv"

    write_json(
        paper,
        {
            "summary": {
                "rows": 2,
                "paper_supported_rows": 0,
                "paper_soft_supported_rows": 0,
                "by_permission": {"paper_blocked_by_signal_state": 1},
            },
            "rows": [],
        },
    )
    write_json(
        no_conveyor,
        {
            "summary": {
                "collecting_paper_rows": 0,
                "paper_conveyor_candidate_rows": 0,
                "by_status": {"watch_next_window": 1},
            },
            "rows": [
                no_row(),
                no_row(
                    icao="CYYZ",
                    conveyor_status="watch_preflip_active_suppressed",
                    conveyor_reason="raw_active_but_selected_strategy_bucket_quote_missing",
                    raw_preflip_signal_status="active",
                    preflip_signal_status="not_active",
                ),
            ],
        },
    )
    write_json(fate, {"summary": {"active_observation_rows": 0, "reclassified_rows": 2, "pending_truth_rows": 2}})
    write_json(strict, {"summary": {"strict_paper_signal_candidates": 0}})
    write_json(go, {"summary": {"go_no_go_verdict": "wait_supported_rows"}})

    payload = board.build_payload(
        paper_json=paper,
        no_conveyor_json=no_conveyor,
        observation_fate_json=fate,
        strict_json=strict,
        go_no_go_json=go,
        generated_at_utc="2026-06-27T12:00:00+00:00",
    )
    board.write_outputs(payload, output_json=out_json, output_md=out_md, output_csv=out_csv)

    assert payload["read_only"] is True
    assert payload["paper_only"] is True
    assert payload["orders_sent"] == 0
    assert payload["telegram_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert payload["summary"]["movement_state"] == "no_current_paper_entry"
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert payload["summary"]["top_frontier_blocker"] == "selected_strategy_bucket_quote_missing"
    assert "repair_bucket_quote_alignment_before_any_filter_change" in payload["summary"]["safe_daily_levers"]
    assert payload["rows"][0]["icao"] == "CYYZ"
    assert payload["rows"][0]["frontier_blocker"] == "selected_strategy_bucket_quote_missing"
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()


def test_no_entry_frontier_reports_existing_movement(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    no_conveyor = tmp_path / "no_conveyor.json"
    fate = tmp_path / "fate.json"
    strict = tmp_path / "strict.json"
    go = tmp_path / "go.json"

    write_json(paper, {"summary": {"rows": 1, "paper_supported_rows": 0, "paper_soft_supported_rows": 1}, "rows": []})
    write_json(no_conveyor, {"summary": {"collecting_paper_rows": 1, "paper_conveyor_candidate_rows": 0}, "rows": []})
    write_json(fate, {"summary": {"active_observation_rows": 0}})
    write_json(strict, {"summary": {"strict_paper_signal_candidates": 0}})
    write_json(go, {"summary": {"automation_verdict": "wait_supported_rows"}})

    payload = board.build_payload(
        paper_json=paper,
        no_conveyor_json=no_conveyor,
        observation_fate_json=fate,
        strict_json=strict,
        go_no_go_json=go,
        generated_at_utc="2026-06-27T12:00:00+00:00",
    )

    assert payload["summary"]["movement_state"] == "paper_movement_present"
    assert payload["summary"]["paper_soft_supported_rows"] == 1
    assert payload["summary"]["no_conveyor_collecting_rows"] == 1
