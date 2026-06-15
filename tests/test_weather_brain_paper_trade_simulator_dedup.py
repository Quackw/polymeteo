import sys
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    preflip_row,
    truth_row,
)


def test_duplicate_alignment_rows_count_as_one_paper_case(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(strategy="confirmed_bucket_lag", source_board="strategy_decision_board"),
            alignment_row(strategy="confirmed_bucket_lag", source_board="strategy_focus_execution_board"),
        ],
        truth_rows=[truth_row()],
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["raw_rows_before_dedup"] == 2
    assert payload["summary"]["duplicate_paper_cases"] == 1
    assert payload["summary"]["duplicate_rows_removed"] == 1
    assert payload["summary"]["paper_supported_rows"] == 1
    assert payload["summary"]["paper_wins"] == 1
    row = payload["rows"][0]
    assert row["paper_case_duplicate_count"] == 2
    assert row["paper_case_source_boards"] == ["strategy_decision_board", "strategy_focus_execution_board"]


def test_duplicate_tie_prefers_strategy_decision_board_as_canonical_source(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_decision_board",
                side="NO",
                strategy_bucket=72,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_focus_execution_board",
                side="NO",
                strategy_bucket=72,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["source_board"] == "strategy_decision_board"
    assert row["paper_case_source_boards"] == ["strategy_decision_board", "strategy_focus_execution_board"]
    assert row["paper_case_duplicate_count"] == 2


def test_duplicate_paper_case_keeps_highest_evidence_and_conservative_seen(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_decision_board",
                weather_brain_gate="weather_brain_primary_aligned",
            ),
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_focus_execution_board",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        truth_rows=[truth_row()],
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["paper_supported_rows"] == 1
    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_outcome"] == "paper_win"
    assert row["most_conservative_permission_seen"] == "paper_blocked_by_weather_brain"
    assert row["paper_case_canonical_selection"] == "highest_evidence_permission"
    assert row["paper_case_permissions_seen"] == ["paper_blocked_by_weather_brain", "paper_sim_weather_supported"]
    assert row["paper_case_history_key"] == "KMIA|2026-06-04|confirmed_bucket_lag|YES|82"


def test_duplicate_soft_and_blocked_case_keeps_soft_canonical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_decision_board",
                side="NO",
                strategy_bucket=90,
                strategy_price=0.04,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
            alignment_row(
                strategy="pre_peak_stall_upper_NO",
                source_board="strategy_focus_execution_board",
                side="NO",
                strategy_bucket=90,
                strategy_price=0.04,
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        truth_rows=[truth_row(truth_bucket=82)],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=90,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "active", "reasons": ["pre_peak_stall_upper_NO"]},
                yes_price=0.04,
                weather_path_status="supports_early_heating_path",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_case_permissions_seen"] == ["paper_blocked_by_weather_brain", "paper_sim_weather_supported_soft"]
    assert row["most_conservative_permission_seen"] == "paper_blocked_by_weather_brain"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_duplicate_strict_and_trial_case_keeps_strict_canonical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_decision_board",
                weather_brain_gate="weather_brain_primary_aligned",
            ),
            alignment_row(
                strategy="confirmed_bucket_lag",
                source_board="strategy_focus_execution_board",
                weather_brain_gate="weather_brain_runner_supported",
            ),
        ],
        truth_rows=[truth_row()],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_case_permissions_seen"] == ["paper_sim_weather_supported", "paper_trial_weather_supported"]
    assert row["most_conservative_permission_seen"] == "paper_trial_weather_supported"
    assert payload["summary"]["paper_supported_rows"] == 1


def test_history_accumulates_paper_case_across_snapshot_rebuilds(tmp_path: Path) -> None:
    first = build(
        tmp_path,
        alignment_rows=[alignment_row(strategy="confirmed_bucket_lag")],
        truth_rows=[truth_row()],
    )
    first_history = sim.build_history_payload(first, {"rows": []})

    second = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                strategy="confirmed_bucket_lag",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[truth_row()],
    )
    second_history = sim.build_history_payload(second, first_history)

    summary = second_history["summary"]
    assert summary["history_rows"] == 1
    assert summary["history_ever_strict_supported_rows"] == 1
    assert summary["history_ever_closed_rows"] == 1
    assert summary["history_strict_performance"]["closed_rows"] == 1
    assert summary["history_strict_performance"]["wins"] == 1

    row = second_history["rows"][0]
    assert row["current_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["ever_strict_supported"] is True
    assert row["historical_paper_outcome"] == "paper_win"
    assert row["historical_paper_pnl_usd"] == 3.0
    assert row["paper_permissions_seen_history"] == [
        "paper_blocked_by_weather_brain",
        "paper_sim_weather_supported",
    ]

