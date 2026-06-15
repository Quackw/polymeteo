from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


def test_defaulted_price_with_no_candidate_bucket_explains_price_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "true_missing_candidate"
    assert row["price_context_entry_timing_state"] == "entry_window"
    assert row["price_context_market_status"] == "no_candidate_bucket"
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"true_missing_candidate": 1}
    assert payload["summary"]["by_required_price_context_repair_class"] == {"true_missing_candidate": 1}
    assert any(
        item["repair_class"] == "price_context:true_missing_candidate"
        and item["next_action"] == "repair candidate bucket generation; no candidate or primary fallback is available"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_missing_candidate_bucket_with_primary_bucket_is_linkage_not_plain_no_candidate(tmp_path: Path) -> None:
    aligned = build(
        tmp_path / "aligned",
        [
            paper_row(
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )
    aligned_row = aligned["rows"][0]
    assert aligned_row["price_context_diagnostic_class"] == "primary_fallback_aligned"
    assert aligned_row["price_context_repair_class"] == "primary_fallback_aligned_current"
    assert aligned_row["price_context_primary_bucket"] == 16
    assert aligned_row["price_context_primary_bucket_delta"] == 0
    assert aligned["summary"]["by_required_price_context_diagnostic_class"] == {
        "primary_fallback_aligned": 1
    }
    assert aligned["summary"]["by_required_price_context_repair_class"] == {
        "primary_fallback_aligned_current": 1
    }
    assert not any(
        item["repair_class"] == "price_context:no_candidate_bucket"
        for item in aligned["summary"]["strict_flow_repair_worklist"]
    )

    mismatched = build(
        tmp_path / "mismatched",
        [
            paper_row(
                strategy_bucket=18,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )
    mismatched_row = mismatched["rows"][0]
    assert mismatched_row["price_context_diagnostic_class"] == "primary_fallback_mismatch"
    assert mismatched_row["price_context_repair_class"] == "primary_fallback_mismatch_current"
    assert mismatched_row["price_context_primary_bucket_delta"] == -2


def test_primary_fallback_mismatch_wait_row_without_bucket_is_non_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_observation",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                paper_timing_label="entry_window",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "primary_fallback_mismatch"
    assert row["price_context_repair_class"] == "strategy_bucket_absent_non_actionable"
    assert summary["by_defaulted_price_repair_context"] == {
        "strategy_bucket_absent_non_actionable": 1
    }
    assert not any(
        item["repair_class"] == "price_context:primary_fallback_mismatch_current"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "price_context:strategy_bucket_absent_non_actionable"
        and item["priority"] == "INFO"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_primary_fallback_mismatch_late_rows_are_shadow_not_active_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=18,
                paper_timing_label="late_hold",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "primary_fallback_mismatch"
    assert row["price_context_repair_class"] == "primary_fallback_mismatch_late_or_historical"
    assert row["effective_flow_blocker_class"] == "timing"
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "primary_fallback_mismatch_late_or_historical": 1
    }


def test_primary_fallback_aligned_late_rows_are_stale_not_current_frontier(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=16,
                paper_timing_label="late_hold",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "primary_fallback_aligned"
    assert row["price_context_repair_class"] == "primary_fallback_aligned_late_or_historical"
    assert row["effective_flow_blocker_class"] == "timing"
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "primary_fallback_aligned_late_or_historical": 1
    }
    assert payload["summary"]["price_default_diagnostic_actions"] == [
        {
            "context": "primary_fallback_aligned_late_or_historical",
            "rows": 1,
            "severity": "P3",
            "next_action": "keep as stale/late primary-fallback alignment evidence; inspect only if it recurs in current entry window",
        }
    ]


def test_missing_strategy_bucket_without_concrete_strategy_is_non_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_observation",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                paper_timing_label="late_hold",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=16,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="missing_strategy_bucket",
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "missing_strategy_bucket"
    assert row["price_context_repair_class"] == "strategy_bucket_absent_non_actionable"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "strategy_bucket_absent_non_actionable": 1
    }
    assert any(
        item["repair_class"] == "price_context:strategy_bucket_absent_non_actionable"
        and item["priority"] == "INFO"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_strategy_without_bucket_wait_row_is_not_active_effective_flow_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="LFPG",
                city="Paris",
                strategy="thermal_missing_identity",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="bucket_alignment",
                diagnostic_blocker_subclass="bucket_alignment:cancelled",
                diagnostic_blocker_reason_group="strategy_without_bucket",
                paper_timing_label="entry_window",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="LFPG",
                candidate_next_bucket=None,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
        city_timing_rows=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "local_date": "2026-06-08",
                "timing_status": "sniper_window_watch",
                "recommended_action": "watch_current_window",
                "tg_timing_allowed": True,
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["effective_flow_blocker_class"] == "non_actionable_strategy_without_bucket"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_strategy_without_bucket": 1}
    assert not any(
        item["repair_class"] == "active_effective_flow:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "underlying_diagnostic:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_missing_preflip_snapshot_without_concrete_strategy_is_non_actionable(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="thermal_missing_identity",
                side="WAIT",
                strategy_bucket=None,
                weather_brain_gate="strategy_without_bucket",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "missing_preflip_city_snapshot"
    assert row["price_context_repair_class"] == "missing_preflip_snapshot_non_actionable"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "missing_preflip_snapshot_non_actionable": 1
    }
