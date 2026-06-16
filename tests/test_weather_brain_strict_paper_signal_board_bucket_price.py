from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


def test_defaulted_price_with_missing_market_quote_explains_quote_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=82,
                market_comparison={
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "market_compare_status": "candidate_quote_missing_price",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_quote_missing_price"
    assert row["price_context_market_status"] == "candidate_quote_missing_price"
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"candidate_quote_missing_price": 1}
    assert payload["current_filter_diagnostic_class_counts"] == payload["summary"]["by_diagnostic_blocker_class"]
    assert payload["current_filter_repair_class_counts"] == payload["summary"]["by_underlying_repair_class"]


def test_strategy_without_bucket_no_bucket_row_does_not_raise_unlinked_market_price_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=91,
                weather_brain_gate="strategy_without_bucket",
                paper_outcome="paper_not_simulated_no_bucket",
                paper_permission="paper_blocked_by_signal_state",
                paper_timing_label="too_early_preheat",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=91,
                candidate_bucket_link_status="candidate_aligned",
                candidate_bucket_source="runner_next",
                market_comparison={
                    "candidate_market_yes_price": 0.49,
                    "candidate_market_no_price": 0.51,
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "unlinked_market_price"
    assert row["price_context_repair_class"] == "strategy_bucket_absent_non_actionable"
    assert summary["by_defaulted_price_repair_context"] == {
        "strategy_bucket_absent_non_actionable": 1
    }
    assert not any(
        item["repair_class"] == "price_context:unlinked_market_price"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "price_context:strategy_bucket_absent_non_actionable"
        and item["priority"] == "INFO"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_missing_raw_price_is_diagnosed_without_default_flag(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(entry_price=0.5, entry_price_raw=None, entry_price_defaulted=False)])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "missing_raw_price"


def test_invalid_raw_price_is_diagnosed_as_price_blocker(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(entry_price=1.2, entry_price_raw=1.2, entry_price_defaulted=False)])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "invalid_raw_price"


def test_non_money_lane_missing_price_is_diagnostic_not_operator_watch_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_observation",
                side="WAIT",
                strategy_bucket=None,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "non_actionable:defaulted_price"
    assert row["price_required_for_strict_watch"] is False
    assert "price_defaulted_or_missing" not in row["blockers"]
    assert "not_money_lane_strategy" in row["blockers"]
    assert payload["summary"]["by_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["by_price_relevance_class"] == {"non_actionable:defaulted_price": 1}
    assert payload["summary"]["by_required_price_diagnostic_class"] == {}
    assert payload["summary"]["price_default_bottleneck_status"] == "clear_non_actionable_defaults_only"
    assert payload["summary"]["price_default_operator_status"] == "not_current_strict_bottleneck"
    assert "none are gate-relevant strict candidates" in payload["summary"]["price_default_operator_interpretation"]
    assert payload["summary"]["price_default_diagnostic_actions"] == [
        {
            "context": "missing_preflip_snapshot_current",
            "rows": 1,
            "severity": "P2",
            "next_action": "restore current preflip snapshot coverage for this city/date",
        }
    ]
    assert payload["summary"]["price_defaulted_rows"] == 1
    assert payload["summary"]["price_defaulted_gate_relevant_rows"] == 0
    assert payload["summary"]["by_defaulted_price_non_actionable_reason"] == {"missing_preflip_city_snapshot|passed|entry_window": 1}
    assert payload["summary"]["price_blocker_icaos"] == []
