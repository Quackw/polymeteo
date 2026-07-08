from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_execution_readiness_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def raw_row(**overrides: object) -> dict:
    row = {
        "raw_watch_case_key": "HKO|2026-06-28|pre_peak_stall_upper_NO|NO|32",
        "closeout_status": "raw_watch_win",
        "icao": "HKO",
        "local_date": "2026-06-28",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "truth_bucket": 30,
        "entry_no_price": 0.0135,
        "best_no_ask": 0.014,
        "no_pool_size": 5.0,
        "no_token_id": "no-1",
        "liquidity_snapshot_status": "ok",
        "liquidity_snapshot_at_utc": "2026-06-28T05:20:13+00:00",
        "paper_permission": "paper_watch_only_review",
        "timing_label": "entry_window",
        "preflip_signal_status": "watch",
        "paper_pnl_usd": 73.0741,
    }
    row.update(overrides)
    return row


def test_execution_readiness_marks_full_liquidity_proof_ready(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(raw, {"rows": [raw_row()]})

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-28T00:00:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 1
    assert payload["summary"]["not_execution_ready_rows"] == 0
    assert payload["rows"][0]["execution_blockers"] == []


def test_execution_readiness_blocks_paper_only_after_fact_rows(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    no_token_id=None,
                    best_no_ask=None,
                    no_pool_size=None,
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-28T00:00:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 0
    assert payload["summary"]["not_execution_ready_rows"] == 1
    assert payload["summary"]["active_after_fact_timing_not_live_eligible_rows"] == 1
    assert payload["summary"]["active_cancelled_signal_not_live_eligible_rows"] == 1
    assert payload["summary"]["historical_after_fact_timing_not_live_eligible_rows"] == 0
    assert payload["summary"]["historical_cancelled_signal_not_live_eligible_rows"] == 0
    blockers = payload["rows"][0]["execution_blockers"]
    assert "missing_no_token_id" in blockers
    assert "missing_live_best_no_ask" in blockers
    assert "after_fact_timing_not_live_eligible" in blockers
    assert "cancelled_signal_not_live_eligible" in blockers
    queue = {row["blocker"]: row for row in payload["summary"]["active_execution_repair_queue"]}
    assert queue["after_fact_timing_not_live_eligible"]["repair"] == "capture earlier before the market move"
    assert queue["cancelled_signal_not_live_eligible"]["rows"] == 1
    assert payload["summary"]["active_execution_blocker_rows"] == 1
    assert payload["summary"]["historical_only_not_ready_rows"] == 0
    assert payload["summary"]["active_execution_repair_examples"][0]["icao"] == "HKO"


def test_execution_readiness_marks_historical_missing_book_as_unrecoverable(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    no_token_id=None,
                    best_no_ask=None,
                    no_pool_size=None,
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-29T00:00:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 0
    assert payload["summary"]["not_execution_ready_rows"] == 1
    assert payload["summary"]["historical_book_snapshot_unrecoverable_rows"] == 1
    assert payload["summary"]["active_missing_full_book_rows"] == 0
    assert payload["summary"]["historical_after_fact_timing_not_live_eligible_rows"] == 1
    assert payload["summary"]["historical_cancelled_signal_not_live_eligible_rows"] == 1
    assert payload["summary"]["active_after_fact_timing_not_live_eligible_rows"] == 0
    assert payload["summary"]["active_cancelled_signal_not_live_eligible_rows"] == 0
    assert payload["summary"]["active_execution_repair_queue"] == []
    assert payload["summary"]["active_execution_repair_examples"] == []
    assert payload["summary"]["active_execution_blocker_rows"] == 0
    assert payload["summary"]["historical_only_not_ready_rows"] == 1
    blockers = payload["rows"][0]["execution_blockers"]
    assert "historical_book_snapshot_unrecoverable" in blockers
    assert "historical_after_fact_timing_not_live_eligible" in blockers
    assert "historical_cancelled_signal_not_live_eligible" in blockers
    assert "missing_no_token_id" not in blockers
    assert "missing_live_best_no_ask" not in blockers
    assert "missing_no_orderbook_depth" not in blockers
    assert "after_fact_timing_not_live_eligible" not in blockers
    assert "cancelled_signal_not_live_eligible" not in blockers


def test_execution_readiness_marks_historical_missing_depth_as_unrecoverable(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    no_pool_size=None,
                    best_no_ask=0.999,
                    no_token_id="no-1",
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-29T00:00:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 0
    assert payload["summary"]["not_execution_ready_rows"] == 1
    assert payload["summary"]["historical_orderbook_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["active_missing_no_depth_rows"] == 0
    blockers = payload["rows"][0]["execution_blockers"]
    assert "historical_orderbook_depth_unrecoverable" in blockers
    assert "missing_no_orderbook_depth" not in blockers


def test_execution_readiness_marks_historical_worse_ask_as_unrecoverable(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    entry_no_price=0.01,
                    best_no_ask=0.999,
                    no_pool_size=100.0,
                    no_token_id="no-1",
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-29T00:00:00+00:00")

    assert payload["summary"]["historical_live_no_ask_worse_than_entry_rows"] == 1
    assert payload["summary"]["active_live_no_ask_worse_than_entry_rows"] == 0
    blockers = payload["rows"][0]["execution_blockers"]
    assert "historical_live_no_ask_worse_than_entry" in blockers
    assert "live_no_ask_worse_than_paper_entry" not in blockers


def test_execution_readiness_marks_historical_thin_depth_as_unrecoverable(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    best_no_ask=0.014,
                    no_pool_size=0.25,
                    no_token_id="no-1",
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-29T00:00:00+00:00")

    assert payload["summary"]["historical_thin_orderbook_depth_unrecoverable_rows"] == 1
    assert payload["summary"]["active_thin_no_depth_rows"] == 0
    blockers = payload["rows"][0]["execution_blockers"]
    assert "historical_thin_orderbook_depth_unrecoverable" in blockers
    assert "thin_no_orderbook_depth" not in blockers


def test_execution_readiness_does_not_inherit_after_fact_blockers_for_fast_radar(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    raw_watch_case_key="RJTT|2026-06-30|pre_peak_stall_upper_NO|NO|27",
                    closeout_status="pending_truth",
                    icao="RJTT",
                    local_date="2026-06-30",
                    strategy_bucket=27,
                    truth_bucket=None,
                    entry_no_price=0.015,
                    best_no_ask=0.015,
                    no_pool_size=28690.93948,
                    no_token_id="no-rjtt",
                    watch_status="fast_quote_radar_watch",
                    lane="fast_quote_radar",
                    fast_quote_radar_target_key="RJTT|2026-06-30|pre_peak_stall_upper_NO|NO|27",
                    paper_permission="paper_blocked_after_fact_market_moved",
                    preflip_signal_status="cancelled",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-06-30T07:30:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 1
    assert payload["summary"]["by_watch_status_readiness"]["fast_quote_radar_watch:execution_evidence_present"] == 1
    assert payload["rows"][0]["execution_blockers"] == []


def test_execution_readiness_blocks_stale_fast_radar_watch(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    write_json(
        raw,
        {
            "rows": [
                raw_row(
                    raw_watch_case_key="KBKF|2026-07-06|pre_peak_stall_upper_NO|NO|96",
                    closeout_status="pending_truth",
                    icao="KBKF",
                    local_date="2026-07-06",
                    strategy_bucket=96,
                    truth_bucket=None,
                    entry_no_price=0.01,
                    best_no_ask=0.0005,
                    no_pool_size=8150.0,
                    no_token_id="no-kbkf",
                    watch_status="fast_quote_radar_watch",
                    lane="fast_quote_radar",
                    fast_quote_radar_target_key="KBKF|2026-07-06|pre_peak_stall_upper_NO|NO|96",
                    quote_capture_status="stale_fast_quote_radar_watch",
                )
            ]
        },
    )

    payload = build_payload(raw_closeout_json=raw, generated_at_utc="2026-07-07T07:30:00+00:00")

    assert payload["summary"]["execution_evidence_present_rows"] == 0
    assert payload["summary"]["not_execution_ready_rows"] == 1
    assert payload["summary"]["active_execution_repair_queue"][0]["blocker"] == "fast_radar_not_current_cheap_no_visible"
    assert payload["rows"][0]["execution_blockers"] == ["fast_radar_not_current_cheap_no_visible"]
