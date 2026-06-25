import json
from pathlib import Path

from scripts import weather_brain_no_paper_conveyor_board as board


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def row(**overrides: object) -> dict:
    base = {
        "icao": "KSEA",
        "city": "Seattle",
        "local_date": "2026-06-25",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 68,
        "entry_price": 0.5,
        "paper_permission": "paper_blocked_by_signal_state",
        "paper_outcome": "paper_pending_truth",
        "paper_timing_label": "too_early_preheat",
        "preflip_signal_status": "cancelled",
        "preflip_alert_status": "observe_only",
        "diagnostic_blocker_class": "timing",
        "diagnostic_blocker_reason_group": "timing_too_early_preheat:cancelled",
    }
    base.update(overrides)
    return base


def test_no_paper_conveyor_classifies_current_no_rows(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "generated_at_utc": "2026-06-25T12:00:00+00:00",
            "rows": [
                row(icao="KSEA"),
                row(icao="KORD", paper_permission="paper_observation_candidate", paper_timing_label="entry_window"),
                row(icao="KLGA", paper_permission="paper_blocked_after_fact_market_moved", diagnostic_blocker_reason_group="after_fact_market_already_moved"),
                row(icao="CYYZ", entry_price=0.95),
                row(icao="RJTT", side="YES", strategy="yes_ladder_hot"),
                row(icao="WMKK", strategy="confirmed_bucket_lag", side="YES"),
            ],
        },
    )

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=tmp_path / "missing_preflip.json",
        generated_at_utc="2026-06-25T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 4
    assert payload["summary"]["collecting_paper_rows"] == 1
    assert payload["summary"]["watch_next_window_rows"] == 1
    assert payload["summary"]["blocked_after_fact_rows"] == 1
    assert payload["summary"]["by_status"]["blocked_price_too_expensive"] == 1
    by_icao = {item["icao"]: item for item in payload["rows"]}
    assert by_icao["KSEA"]["conveyor_status"] == "watch_next_window"
    assert by_icao["KORD"]["conveyor_status"] == "collecting_paper"
    assert by_icao["KLGA"]["conveyor_status"] == "blocked_after_fact"
    assert by_icao["CYYZ"]["conveyor_status"] == "blocked_price_too_expensive"


def test_no_paper_conveyor_keeps_historical_replay_out_of_current_candidates(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                row(
                    icao="EFHK",
                    paper_outcome="paper_blocked_replay_would_win",
                    paper_timing_label="unknown",
                    preflip_signal_status="not_linked",
                    diagnostic_blocker_class="brain",
                )
            ]
        },
    )

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=tmp_path / "missing_preflip.json",
        generated_at_utc="2026-06-25T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["rows"][0]["conveyor_status"] == "historical_replay_only"


def test_no_paper_conveyor_separates_raw_active_preflip_suppression(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    preflip = tmp_path / "preflip.json"
    write_json(
        paper,
        {
            "rows": [
                row(
                    icao="RPLL",
                    preflip_signal_status="not_active",
                    paper_timing_label="too_early_preheat",
                    diagnostic_blocker_reason_group="timing_too_early_preheat:not_active",
                )
            ]
        },
    )
    write_json(
        preflip,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "local_date": "2026-06-25",
                    "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                }
            ]
        },
    )

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=preflip,
        generated_at_utc="2026-06-25T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["rows"][0]["raw_preflip_signal_status"] == "active"
    assert payload["rows"][0]["conveyor_status"] == "watch_preflip_active_suppressed"
    assert payload["rows"][0]["conveyor_reason"] == "raw_signal_active_without_tg_review_candidate"


def test_no_paper_conveyor_explains_raw_active_missing_strategy_quote(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    preflip = tmp_path / "preflip.json"
    write_json(
        paper,
        {
            "rows": [
                row(
                    icao="RPLL",
                    entry_price=0.5,
                    entry_price_defaulted=True,
                    preflip_signal_status="not_active",
                    price_context_diagnostic_class="strategy_above_candidate_quote_missing",
                    paper_timing_label="too_early_preheat",
                    diagnostic_blocker_reason_group="timing_too_early_preheat:not_active",
                )
            ]
        },
    )
    write_json(
        preflip,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "local_date": "2026-06-25",
                    "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                }
            ]
        },
    )

    payload = board.build_payload(
        paper_json=paper,
        preflip_json=preflip,
        generated_at_utc="2026-06-25T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["rows"][0]["conveyor_status"] == "watch_preflip_active_suppressed"
    assert payload["rows"][0]["conveyor_reason"] == "raw_active_but_selected_strategy_bucket_quote_missing"
