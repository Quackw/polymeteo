from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_pre_signal_closeout_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def pre_signal_watch(**overrides: object) -> dict:
    row = {
        "watch_status": "pre_signal_radar_watch",
        "watch_reason": "market_inertia_pre_signal_upper_no",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-07-08",
        "strategy": "pre_signal_upper_NO",
        "strategy_bucket": 31,
        "weather_primary_bucket": 30,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.002,
        "liquidity_snapshot_status": "ok",
        "liquidity_snapshot_at_utc": "2026-07-08T13:45:00+00:00",
        "event_url": "https://polymarket.com/event/test",
        "yes_token_id": "yes-1",
        "no_token_id": "no-1",
        "best_yes_ask": 0.998,
        "best_no_ask": 0.002,
        "yes_pool_size": 10.0,
        "no_pool_size": 6260.17,
        "paper_permission": "not_requested_pre_signal",
        "timing_label": "pre_signal_candidate_forming",
        "preflip_signal_status": "candidate_forming",
        "weather_brain_gate": "pre_signal_radar_sensor",
        "quote_capture_status": "cheap_no_before_signal",
        "quote_capture_blocker_reason": "fresh cheap NO ask visible before closeout scoring",
        "fast_quote_radar_target_key": "HKO|2026-07-08|pre_signal_upper_NO|NO|31",
        "execution_proof_status": "complete_cheap_current_quote_proof",
        "execution_proof_captured_at_utc": "2026-07-08T13:45:00+00:00",
        "lane": "pre_signal_radar",
    }
    row.update(overrides)
    return row


def truth(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "local_date": "2026-07-08",
        "truth_bucket": 30,
        "truth_max_c": 30.4,
        "truth_source": "weather_brain_truth_audit",
        "audit_verdict": "truth_ready",
        "detected_at_utc": "2026-07-09T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def test_pre_signal_closeout_scores_no_win(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": [pre_signal_watch()]})
    write_json(truth_path, {"rows": [truth()]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-07-09T00:30:00+00:00",
    )

    assert payload["summary"]["closed_rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["losses"] == 0
    assert payload["summary"]["paper_pnl_usd"] == 499.0
    assert payload["summary"]["rows_to_10"] == 9
    assert payload["summary"]["rows_with_no_token"] == 1
    assert payload["summary"]["rows_with_no_depth"] == 1
    assert payload["summary"]["complete_execution_proof_rows"] == 1
    assert payload["rows"][0]["closeout_status"] == "pre_signal_win"
    assert payload["rows"][0]["pre_signal_win"] is True


def test_pre_signal_closeout_scores_no_loss(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": [pre_signal_watch()]})
    write_json(truth_path, {"rows": [truth(truth_bucket=31)]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-07-09T00:30:00+00:00",
    )

    assert payload["summary"]["losses"] == 1
    assert payload["summary"]["paper_pnl_usd"] == -1.0
    assert payload["rows"][0]["closeout_status"] == "pre_signal_loss"
    assert payload["rows"][0]["pre_signal_win"] is False


def test_pre_signal_closeout_ignores_other_watch_lanes(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(
        early,
        {
            "rows": [
                pre_signal_watch(watch_status="fast_quote_radar_watch", lane="fast_quote_radar"),
                pre_signal_watch(watch_status="raw_after_fact_watch", lane="quote_capture_raw_after_fact"),
            ]
        },
    )
    write_json(truth_path, {"rows": [truth()]})

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-07-09T00:30:00+00:00",
    )

    assert payload["summary"]["rows"] == 0
    assert payload["rows"] == []


def test_pre_signal_closeout_preserves_previous_pending_row(tmp_path: Path) -> None:
    early = tmp_path / "early.json"
    truth_path = tmp_path / "truth.json"
    previous = tmp_path / "previous.json"
    write_json(early, {"rows": []})
    write_json(truth_path, {"rows": [truth()]})
    write_json(
        previous,
        {
            "rows": [
                {
                    **pre_signal_watch(),
                    "pre_signal_case_key": "pre_signal|HKO|2026-07-08|pre_signal_upper_NO|NO|31",
                    "first_seen_at_utc": "2026-07-08T13:45:00+00:00",
                    "last_seen_at_utc": "2026-07-08T13:50:00+00:00",
                    "closeout_status": "pending_truth",
                }
            ]
        },
    )

    payload = build_payload(
        early_watch_json=early,
        truth_json=truth_path,
        previous_json=previous,
        generated_at_utc="2026-07-09T00:30:00+00:00",
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["first_seen_at_utc"] == "2026-07-08T13:45:00+00:00"
