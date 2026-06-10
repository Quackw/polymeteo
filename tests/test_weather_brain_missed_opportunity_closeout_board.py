from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from scripts import weather_brain_missed_opportunity_closeout_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "city": "Toronto",
        "local_date": "2026-06-09",
        "strategy": "pre_peak_stall_upper_NO",
        "source_board": "strategy_decision_board",
        "side": "NO",
        "strategy_bucket": 25,
        "paper_case_history_key": "CYYZ|2026-06-09|pre_peak_stall_upper_NO|NO|25",
        "paper_permission": "paper_blocked_by_signal_state",
        "base_paper_permission": "paper_blocked_by_signal_state",
        "paper_outcome": "paper_blocked_replay_would_win",
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
        "diagnostic_blocker_class": "timing",
        "diagnostic_blocker_reason_group": "late_context_core_blocked",
        "paper_timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
        "candidate_bucket_source": "directional_strategy_bucket",
        "preflip_bucket_used_source": "directional_strategy_bucket",
        "preflip_bucket_link_status": "strategy_above_candidate_quote_missing_current",
    }
    row.update(overrides)
    return row


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "local_date": "2026-06-09",
        "truth_bucket": 24,
        "audit_verdict": "exact_hit",
        "truth_source": "weather_history_daily",
        "detected_at_utc": "2026-06-10T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def closeout_row(**overrides: object) -> dict:
    row = {
        "icao": "CYYZ",
        "local_date": "2026-06-09",
        "status": "pending_closeout",
        "resolution_basis": "open_or_current_day",
        "timestamp_utc": "2026-06-09T12:00:00+00:00",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    history_rows: list[dict] | None = None,
    truth_rows: list[dict] | None = None,
    closeout_rows: list[dict] | None = None,
    settlement_rows: list[dict] | None = None,
    today: date = date(2026, 6, 10),
) -> dict:
    paper = tmp_path / "paper.json"
    history = tmp_path / "history.json"
    truth = tmp_path / "truth.json"
    closeout = tmp_path / "closeout.json"
    settlement = tmp_path / "settlement.json"
    write_json(paper, {"rows": paper_rows})
    write_json(history, {"rows": history_rows or []})
    write_json(truth, {"rows": truth_rows or []})
    write_json(closeout, {"rows": closeout_rows or []})
    write_json(settlement, {"rows": settlement_rows or []})
    return board.build_payload(
        paper_json=paper,
        paper_history_json=history,
        truth_json=truth,
        closeout_json=closeout,
        settlement_json=settlement,
        generated_at_utc="2026-06-10T00:00:00+00:00",
        today=today,
    )


def test_blocked_late_hold_row_with_truth_scores_blocked_seen(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row()],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["lane"] == "blocked_seen_closeout"
    assert row["closeout_status"] == "closed_scored"
    assert row["diagnostic_win"] is True
    assert row["diagnostic_pnl_usd"] is None
    assert row["diagnostic_price_status"] == "price_unavailable_direction_only"
    assert row["promotion_allowed_by_this_board"] is False
    assert payload["summary"]["blocked_seen_closed_rows"] == 1


def test_watch_only_brain_uncertain_row_with_truth_scores_missed_opportunity(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                paper_permission="paper_watch_only_brain_uncertain",
                base_paper_permission="paper_watch_only_brain_uncertain",
                paper_outcome="paper_blocked_replay_would_win",
                preflip_signal_status="active",
                paper_timing_label="entry_window",
            )
        ],
        truth_rows=[truth_row(truth_bucket=24)],
    )

    row = payload["rows"][0]
    assert row["lane"] == "missed_opportunity_closeout"
    assert row["closeout_status"] == "closed_scored"
    assert row["diagnostic_win"] is True
    assert payload["summary"]["missed_opportunity_closed_rows"] == 1


def test_past_row_without_truth_is_missing_truth_source(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row(local_date="2026-06-07", paper_case_history_key="CYYZ|2026-06-07|pre_peak_stall_upper_NO|NO|25")],
        today=date(2026, 6, 10),
    )

    row = payload["rows"][0]
    assert row["closeout_status"] == "missing_truth_source"
    assert payload["summary"]["missing_truth_source_rows"] == 1


def test_exact_pending_truth_row_is_missing_truth_source_not_date_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row()],
        truth_rows=[truth_row(truth_bucket=None, audit_verdict="pending_truth", truth_source=None)],
        closeout_rows=[closeout_row(local_date="2026-06-07", status="win", actual_market_bucket=24)],
        today=date(2026, 6, 10),
    )

    row = payload["rows"][0]
    assert row["closeout_status"] == "missing_truth_source"
    assert "exact-date pending row" in row["closeout_detail"]
    assert payload["summary"]["date_mismatch_rows"] == 0


def test_current_day_without_truth_is_pending_open_day(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[paper_row(local_date="2026-06-10", paper_case_history_key="CYYZ|2026-06-10|pre_peak_stall_upper_NO|NO|25")],
        today=date(2026, 6, 10),
    )

    row = payload["rows"][0]
    assert row["closeout_status"] == "pending_open_day"
    assert payload["summary"]["pending_open_day_rows"] == 1


def test_lanes_keep_strict_soft_trial_and_blocked_separate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="KORD",
                paper_case_history_key="KORD|2026-06-09|confirmed_bucket_lag|YES|87",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=87,
                paper_permission="paper_sim_weather_supported",
                paper_outcome="paper_win",
                paper_pnl_usd=3.0,
            ),
            paper_row(
                icao="KLAX",
                paper_case_history_key="KLAX|2026-06-09|pre_peak_stall_upper_NO|NO|73",
                strategy_bucket=73,
                paper_permission="paper_sim_weather_supported_soft",
                paper_outcome="paper_loss",
                paper_pnl_usd=-1.0,
            ),
            paper_row(
                icao="KSEA",
                paper_case_history_key="KSEA|2026-06-09|confirmed_bucket_lag|YES|66",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=66,
                paper_permission="paper_trial_weather_supported",
                paper_outcome="paper_win",
                paper_pnl_usd=3.0,
            ),
            paper_row(
                icao="KBKF",
                paper_case_history_key="KBKF|2026-06-09|pre_peak_stall_upper_NO|NO|89",
                strategy_bucket=89,
                paper_permission="paper_blocked_by_weather_brain",
            ),
        ],
        truth_rows=[
            truth_row(icao="KORD", truth_bucket=87),
            truth_row(icao="KLAX", truth_bucket=73),
            truth_row(icao="KSEA", truth_bucket=66),
            truth_row(icao="KBKF", truth_bucket=85),
        ],
    )

    assert payload["summary"]["by_lane"] == {
        "supported_closeout": 1,
        "soft_closeout": 1,
        "trial_closeout": 1,
        "blocked_seen_closeout": 1,
    }
    assert payload["summary"]["supported_closed_rows"] == 1
    assert payload["summary"]["soft_closed_rows"] == 1
    assert payload["summary"]["trial_closed_rows"] == 1
    assert payload["summary"]["blocked_seen_closed_rows"] == 1


def test_stale_history_missing_bucket_is_skipped_when_current_row_has_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="KBKF",
                paper_case_history_key="KBKF|2026-06-09|printed_bucket_market_lag_v2|YES|90",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=90,
                paper_permission="paper_blocked_by_signal_state",
            )
        ],
        history_rows=[
            paper_row(
                icao="KBKF",
                paper_case_history_key="KBKF|2026-06-09|printed_bucket_market_lag_v2|YES|",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                paper_permission="paper_blocked_by_signal_state",
            )
        ],
        truth_rows=[truth_row(icao="KBKF", truth_bucket=90)],
    )

    assert len(payload["rows"]) == 1


def test_past_trade_missing_bucket_is_historical_unrecoverable_not_current_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(
                icao="KBKF",
                local_date="2026-06-09",
                paper_case_history_key="KBKF|2026-06-09|printed_bucket_market_lag_v2|YES|",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                paper_permission="paper_blocked_by_signal_state",
            )
        ],
        truth_rows=[truth_row(icao="KBKF", truth_bucket=90)],
        today=date(2026, 6, 10),
    )

    row = payload["rows"][0]
    assert row["lineage_joinable"] is False
    assert row["lineage_gap_scope"] == "historical_unrecoverable_lineage_gap"
    assert row["active_lineage_repair_required"] is False
    assert payload["summary"]["unjoinable_rows"] == 1
    assert payload["summary"]["current_unjoinable_rows"] == 0
    assert payload["summary"]["historical_unrecoverable_rows"] == 1
    assert payload["summary"]["current_unjoinable_lineage_gaps"] == []
    assert payload["summary"]["historical_unrecoverable_lineage_gaps"][0]["icao"] == "KBKF"
    assert payload["rows"][0]["strategy_bucket"] is None
