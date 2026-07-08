from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_deal_passport_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def watch_row(**overrides: object) -> dict:
    row = {
        "watch_status": "fast_quote_radar_watch",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-07-08",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "weather_primary_bucket": 31,
        "entry_no_price": 0.018,
        "best_no_ask": 0.018,
        "no_pool_size": 5.0,
        "no_token_id": "no-1",
        "liquidity_snapshot_status": "ok",
        "liquidity_snapshot_at_utc": "2026-07-08T06:00:00+00:00",
        "paper_permission": "paper_watch_only_review",
        "timing_label": "entry_window",
        "preflip_signal_status": "watch",
        "execution_proof_status": "complete_cheap_current_quote_proof",
        "closeout_status": "raw_watch_win",
        "truth_bucket": 30,
        "truth_source": "truth_audit",
        "truth_detected_at_utc": "2026-07-09T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def test_deal_passport_marks_complete_closed_row_main_ready(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    raw = tmp_path / "raw.json"
    pre_signal = tmp_path / "pre_signal.json"
    journal = tmp_path / "journal.jsonl"
    write_json(early, {"rows": []})
    write_json(raw, {"rows": [watch_row()]})
    write_json(pre_signal, {"rows": []})

    payload = build_payload(
        early_watch_json=early,
        raw_closeout_json=raw,
        pre_signal_closeout_json=pre_signal,
        passport_journal_jsonl=journal,
        generated_at_utc="2026-07-09T00:00:00+00:00",
    )

    assert payload["summary"]["main_assessment_ready_rows"] == 1
    assert payload["summary"]["research_only_rows"] == 0
    assert payload["rows"][0]["entry_passport_status"] == "complete_entry_passport"
    assert payload["rows"][0]["missing_entry_passport_fields"] == []


def test_deal_passport_keeps_incomplete_or_pre_signal_rows_research_only(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    raw = tmp_path / "raw.json"
    pre_signal = tmp_path / "pre_signal.json"
    journal = tmp_path / "journal.jsonl"
    write_json(
        early,
        {
            "rows": [
                watch_row(
                    watch_status="pre_signal_radar_watch",
                    strategy="pre_signal_upper_NO",
                    paper_permission="not_requested_pre_signal",
                    preflip_signal_status="candidate_forming",
                    closeout_status="pending_truth",
                    no_pool_size=None,
                )
            ]
        },
    )
    write_json(raw, {"rows": []})
    write_json(pre_signal, {"rows": []})

    payload = build_payload(
        early_watch_json=early,
        raw_closeout_json=raw,
        pre_signal_closeout_json=pre_signal,
        passport_journal_jsonl=journal,
        generated_at_utc="2026-07-08T06:00:00+00:00",
    )

    assert payload["summary"]["main_assessment_ready_rows"] == 0
    assert payload["summary"]["research_only_rows"] == 1
    row = payload["rows"][0]
    assert row["entry_passport_status"] == "incomplete_entry_passport"
    assert "no_pool_size" in row["missing_entry_passport_fields"]
    assert "watch_lane_research_only" in row["research_only_reasons"]
    assert "settlement_pending_or_missing" in row["research_only_reasons"]
