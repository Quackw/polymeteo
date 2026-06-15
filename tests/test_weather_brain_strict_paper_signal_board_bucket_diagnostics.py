from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import (
    build,
    paper_row,
    preflip_row,
    write_json,
)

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


def test_defaulted_price_with_different_candidate_bucket_explains_link_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[preflip_row(candidate_next_bucket=23)],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["price_context_candidate_bucket"] == 23
    assert row["price_context_bucket_delta"] == -4
    assert payload["summary"]["by_required_price_context_diagnostic_class"] == {"candidate_bucket_mismatch": 1}
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "candidate_bucket_mismatch_current": 1
    }


def test_review_only_city_quarantine_bucket_mismatch_is_not_active_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_decision="review_only_city_quarantine",
                diagnostic_blocker_class="bucket_alignment",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[preflip_row(candidate_next_bucket=24)],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["effective_flow_blocker_class"] == "non_actionable_city_quarantine"
    assert row["underlying_repair_class"] == "city_quarantine_shadow"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_city_quarantine": 1}


def test_candidate_bucket_mismatch_wait_row_without_concrete_bucket_is_non_actionable(tmp_path: Path) -> None:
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
        preflip_rows=[preflip_row(candidate_next_bucket=23, candidate_bucket_link_status="missing_strategy_bucket")],
        city_timing_rows=[
            {
                "timing_status": "sniper_window_watch",
                "recommended_action": "watch_current_window",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["KORD"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "strategy_bucket_absent_non_actionable"
    assert summary["by_defaulted_price_repair_context"] == {
        "strategy_bucket_absent_non_actionable": 1
    }
    assert not any(
        item["repair_class"] == "price_context:candidate_bucket_mismatch_current"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "price_context:strategy_bucket_absent_non_actionable"
        and item["priority"] == "INFO"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_defaulted_price_with_strategy_above_runner_explains_current_link_status(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=23,
                primary_bucket=22,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=27,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate"
    assert row["price_context_repair_class"] == "strategy_above_candidate_current"
    assert row["price_context_candidate_bucket_source"] == "runner_next"
    assert row["price_context_candidate_bucket_link_status"] == "strategy_above_candidate"
    assert row["price_context_strategy_alignment_bucket"] == 27


def test_strategy_above_candidate_quote_missing_is_current_quote_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=62,
                primary_bucket=61,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=68,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["price_context_repair_class"] == "strategy_above_candidate_quote_missing_current"
    assert row["price_context_market_status"] == "candidate_not_quoted"
    assert row["preflip_candidate_market_yes_price"] == 0.365
    assert row["preflip_candidate_market_no_price"] == 0.635
    assert row["timing_allowed_failure_class"] == "strategy_above_candidate_quote_missing"
    assert row["timing_allowed_core_repair_class"] == "repair_strategy_bucket_quote_before_core_confirmation"
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:strategy_above_candidate_quote_missing"
        and item["priority"] == "P2"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_missing_strategy_alignment_on_defaulted_upper_no_below_candidate_is_not_selected(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=72,
                primary_bucket=71,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=None,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.405,
                    "candidate_market_no_price": 0.595,
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["timing_allowed_failure_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"


def test_missing_strategy_alignment_with_strategy_price_is_not_selected_not_generic_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=66,
                entry_price=0.245,
                entry_price_raw=0.245,
                entry_price_defaulted=False,
                entry_price_source="strategy_price",
                diagnostic_blocker_class="bucket_alignment",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=72,
                primary_bucket=71,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=None,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.405,
                    "candidate_market_no_price": 0.595,
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["timing_allowed_failure_class"] == "strategy_not_selected_by_preflip_alignment"


def test_missing_candidate_with_hydrated_upper_no_alignment_stays_quote_missing_current(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=68,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=None,
                primary_bucket=73,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                strategy_alignment_bucket=68,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_above_candidate_quote_missing"
    assert row["price_context_repair_class"] == "strategy_above_candidate_quote_missing_current"
    assert row["timing_allowed_failure_class"] == "strategy_above_candidate_quote_missing"
    assert row["timing_allowed_core_repair_class"] == "repair_strategy_bucket_quote_before_core_confirmation"


def test_non_selected_strategy_bucket_is_not_current_bucket_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=66,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=62,
                primary_bucket=61,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=68,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["NZWN"]},
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["timing_allowed_failure_class"] == "strategy_not_selected_by_preflip_alignment"
    assert payload["summary"]["by_defaulted_price_repair_context"] == {
        "strategy_not_selected_by_preflip_alignment": 1
    }
    assert not any(
        item["repair_class"] == "timing_window_no_strict_candidate:candidate_bucket_mismatch"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:strategy_not_selected_by_preflip_alignment"
        and item["priority"] == "P3"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_contradicted_non_selected_bucket_is_non_actionable_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="LIMC",
                city="Milan / Malpensa",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="strategy_contradicts_weather_brain",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
                diagnostic_blocker_subclass="bucket_alignment:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment_and_core_market_not_confirming",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="LIMC",
                candidate_next_bucket=32,
                primary_bucket=31,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=None,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.39,
                    "candidate_market_no_price": 0.61,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "LIMC",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["LIMC"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["effective_flow_blocker_class"] == "non_actionable_preflip_not_selected"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_preflip_not_selected": 1}


def test_runner_uncertain_non_selected_bucket_is_non_actionable_effective_flow(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EDDM",
                city="Munich",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
                diagnostic_blocker_subclass="bucket_alignment:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment_and_core_market_not_confirming",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="EDDM",
                candidate_next_bucket=25,
                primary_bucket=24,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=None,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.435,
                    "candidate_market_no_price": 0.565,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "EDDM",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["EDDM"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["effective_flow_blocker_class"] == "non_actionable_preflip_not_selected"
    assert summary["by_effective_flow_blocker_class"] == {"non_actionable_preflip_not_selected": 1}


def test_directional_strategy_bucket_expected_is_not_primary_fallback_mismatch(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=32,
                primary_bucket=27,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=32,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "directional_strategy_bucket_expected"
    assert row["price_context_repair_class"] == "directional_strategy_bucket_quote_missing_current"
    assert row["price_context_primary_bucket_delta"] == -5
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "directional_strategy_bucket_quote_missing_current": 1
    }


def test_directional_strategy_bucket_uses_linked_quote_confirmation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=32,
                primary_bucket=27,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=32,
                market_comparison={"market_compare_status": "no_candidate_bucket"},
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.32,
                    "candidate_market_no_price": 0.68,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "directional_strategy_bucket_expected"
    assert row["price_context_repair_class"] == "directional_strategy_bucket_quote_confirmed_current"
    assert row["price_context_market_status"] == "market_watching_candidate"
    assert row["preflip_candidate_market_yes_price"] == 0.32
    assert row["preflip_candidate_market_no_price"] == 0.68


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


def test_candidate_bucket_mismatch_late_rows_are_split_from_current_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="late_hold",
            )
        ],
        preflip_rows=[preflip_row(candidate_next_bucket=23)],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_late_or_historical"
    assert row["effective_flow_blocker_class"] == "timing"
    assert payload["summary"]["by_required_price_context_repair_class"] == {
        "candidate_bucket_mismatch_late_or_historical": 1
    }
    assert any(
        item["repair_class"] == "price_context:candidate_bucket_mismatch_late_or_historical"
        and "stale/late" in item["next_action"]
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_bucket_alignment_mismatch_is_not_reported_as_strict_price_bottleneck(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="strategy_contradicts_weather_brain",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                diagnostic_blocker_class="bucket_alignment",
                diagnostic_blocker_subclass="bucket_alignment:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment",
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-08",
                candidate_next_bucket=77,
                market_comparison={
                    "candidate_market_yes_price": 0.0065,
                    "candidate_market_no_price": 0.9935,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["KLAX"]},
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["strict_paper_signal_candidate"] is False
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "non_actionable:defaulted_price"
    assert row["price_context_diagnostic_class"] == "candidate_bucket_mismatch"
    assert row["price_context_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["timing_allowed_failure_class"] == "candidate_bucket_mismatch"
    assert row["timing_allowed_core_repair_class"] == "repair_bucket_alignment_before_core_confirmation"
    assert row["timing_allowed_core_confirmation_gap"] == "bucket_mismatch:paper=72:preflip=77"
    assert summary["by_diagnostic_blocker_class"] == {"bucket_alignment": 1}
    assert summary["price_default_bottleneck_status"] == "clear_non_actionable_defaults_only"
    assert summary["price_default_operator_status"] == "not_current_strict_bottleneck"
    assert summary["price_defaulted_gate_relevant_rows"] == 0
    assert summary["by_defaulted_price_context"] == {"candidate_bucket_mismatch": 1}
    assert summary["by_defaulted_price_repair_context"] == {"candidate_bucket_mismatch_current": 1}
    assert any(
        item["repair_class"] == "timing_window_no_strict_candidate:candidate_bucket_mismatch"
        and item["affected_icaos"] == ["KLAX"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "underlying_diagnostic:bucket_alignment"
        for item in summary["strict_flow_repair_worklist"]
    )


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
