from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


def test_timing_masked_sbgr_core_probability_fragile_surfaces_repair_worklist_and_next_action(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                paper_permission="paper_blocked_by_signal_state",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        city_timing_rows=[
            {
                "icao": "SBGR",
                "timing_status": "sniper_window_watch",
                "recommended_action": "local_window_open_need_core_confirmation",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=23,
                primary_bucket=22,
                model_quality_only=True,
                market_comparison={
                    "candidate_core_probability": 0.095164,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.425,
                    "candidate_market_no_price": 0.575,
                },
            )
        ],
    )

    summary = payload["summary"]
    assert any(
        item["repair_class"] == "timing_masked_watch:core_probability_fragile_after_window"
        and item["affected_icaos"] == ["SBGR"]
        and item["next_action"]
        == "wait for the next entry window, then require both stronger core probability and stronger weather trust before strict review"
        for item in summary["strict_flow_repair_worklist"]
    )
    assert "core_probability_fragile_after_window" in summary["next_action"]
    assert "SBGR" in summary["next_action"]


def test_timing_masked_model_quality_gap_mentions_candidate_core_not_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=71,
                paper_timing_label="too_early_preheat",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="timing_too_early_preheat:cancelled",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="medium_weather_trust",
            )
        ],
        city_timing_rows=[
            {
                "icao": "KORD",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KORD",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="KORD",
                candidate_next_bucket=71,
                primary_bucket=70,
                model_quality_only=False,
                market_comparison={
                    "candidate_core_probability": 0.146001,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_market_yes_price": 0.39,
                    "candidate_market_no_price": 0.61,
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_probability_method": "herbie_probability_surface",
                },
            )
        ],
    )

    summary = payload["summary"]
    assert any(
        item["repair_class"] == "timing_masked_watch:model_quality_core_probability_fragile_after_window"
        and item["affected_icaos"] == ["KORD"]
        and item["next_action"]
        == "wait for the next entry window, then refresh model/core probability quality first and keep the row review-only until candidate core confidence leaves late/source-blocked context and weather context strengthens"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_timing_masked_low_core_bridge_beats_generic_probability_surface_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="RKPK",
                city="Busan",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=31,
                paper_timing_label="watch_only",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="medium_weather_trust",
            )
        ],
        city_timing_rows=[
            {
                "icao": "RKPK",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "RKPK",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "model_quality_only": True,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="RKPK",
                candidate_next_bucket=31,
                primary_bucket=30,
                model_quality_only=False,
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.0175,
                    "candidate_market_no_price": 0.9825,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                },
            )
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["timing_masked_repair_class"] == "timing_masked_watch:review_only_low_core_bridge_after_window"
    assert row["timing_masked_repair_next_action"] == (
        "wait for the next entry window, then keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge"
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:review_only_low_core_bridge_after_window"
        and item["affected_icaos"] == ["RKPK"]
        and item["next_action"]
        == "wait for the next entry window, then keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_timing_masked_probability_surface_cluster_splits_non_money_lane_and_fragile_rows(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="HKO",
                city="Hong Kong",
                local_date="2026-06-14",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=30,
                paper_timing_label="late_hold",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_late_hold:not_active",
                diagnostic_blocker_reason_group="timing_late_hold:not_active",
                weather_brain_gate="weather_brain_bucket_hold_supported",
            ),
            paper_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                paper_timing_label="watch_only",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
            paper_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=36,
                paper_timing_label="late_hold",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_late_hold:cancelled",
                diagnostic_blocker_reason_group="timing_late_hold:cancelled",
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
        ],
        city_timing_rows=[
            {
                "icao": "HKO",
                "timing_status": "post_close_block",
                "recommended_action": "block_late_local_time",
                "tg_timing_allowed": False,
            },
            {
                "icao": "KATL",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            },
            {
                "icao": "OPKC",
                "timing_status": "post_close_block",
                "recommended_action": "block_late_local_time",
                "tg_timing_allowed": False,
            },
        ],
        preflip_rows=[
            preflip_row(
                icao="HKO",
                local_date="2026-06-14",
                candidate_next_bucket=30,
                primary_bucket=30,
                model_quality_only=True,
            ),
            preflip_row(
                icao="KATL",
                local_date="2026-06-14",
                candidate_next_bucket=85,
                primary_bucket=84,
                model_quality_only=True,
            ),
            preflip_row(
                icao="OPKC",
                local_date="2026-06-14",
                candidate_next_bucket=36,
                primary_bucket=35,
                model_quality_only=True,
            ),
        ],
        telegram_blocker_rows=[
            {
                "icao": "HKO",
                "local_date": "2026-06-14",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": False,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_not_money_lane"},
                    {"blocker": "core_market_edge_unconfirmed"},
                ],
            },
            {
                "icao": "KATL",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_edge_unconfirmed"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
            {
                "icao": "OPKC",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "refresh model/Herbie probability surface before treating this row as Telegram-ready",
                "model_quality_only": False,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
        ],
    )

    rows = {(row["icao"], row["strategy"]): row for row in payload["rows"]}
    summary = payload["summary"]

    assert rows[("HKO", "printed_bucket_market_lag_v2")]["timing_masked_repair_class"] == (
        "timing_masked_watch:non_money_lane_strategy_after_window"
    )
    assert rows[("KATL", "pre_peak_stall_upper_NO")]["timing_masked_repair_class"] == (
        "timing_masked_watch:model_quality_probability_surface_fragile_after_window"
    )
    assert rows[("OPKC", "pre_peak_stall_upper_NO")]["timing_masked_repair_class"] == (
        "timing_masked_watch:model_quality_probability_surface_fragile_after_window"
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:model_quality_probability_surface_fragile_after_window"
        and item["affected_icaos"] == ["KATL", "OPKC"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:non_money_lane_strategy_after_window"
        and item["affected_icaos"] == ["HKO"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert "model_quality_probability_surface_fragile_after_window" in summary["next_action"]
    assert "KATL, OPKC" in summary["next_action"]
    assert "HKO" not in summary["next_action"]


def test_timing_masked_frontier_respects_source_and_price_precedence_before_generic_model_quality(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KAUS",
                city="Austin",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=80,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="too_early_preheat",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="timing_too_early_preheat:cancelled",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
            paper_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=61,
                paper_timing_label="watch_only",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                weather_brain_gate="runner_visible_but_brain_uncertain",
            ),
            paper_row(
                icao="KHOU",
                city="Houston",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                paper_timing_label="watch_only",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                weather_brain_gate="blocked_by_weather_brain_repair",
            ),
        ],
        preflip_rows=[
            preflip_row(
                icao="KAUS",
                local_date="2026-06-14",
                candidate_next_bucket=84,
                primary_bucket=84,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=80,
                model_quality_only=True,
                market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.21,
                    "candidate_market_no_price": 0.79,
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "candidate_not_quoted",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                },
            ),
            preflip_row(
                icao="KBKF",
                local_date="2026-06-14",
                candidate_next_bucket=61,
                primary_bucket=59,
                model_quality_only=True,
                market_comparison={
                    "candidate_core_probability": 0.165075,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.006,
                },
            ),
            preflip_row(
                icao="KHOU",
                local_date="2026-06-14",
                candidate_next_bucket=85,
                primary_bucket=84,
                model_quality_only=True,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                strategy_alignment_bucket=None,
            ),
        ],
        city_timing_rows=[
            {
                "icao": "KAUS",
                "timing_status": "preheat_watch_only",
                "recommended_action": "paper_watch_only_preheat",
                "tg_timing_allowed": False,
            },
            {
                "icao": "KBKF",
                "timing_status": "sniper_window_watch",
                "recommended_action": "local_window_open_need_core_confirmation",
                "tg_timing_allowed": False,
            },
            {
                "icao": "KHOU",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            },
        ],
        telegram_blocker_rows=[
            {
                "icao": "KAUS",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": False,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
            {
                "icao": "KBKF",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
            {
                "icao": "KHOU",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": False,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            },
        ],
        source_reliability_rows=[
            {
                "icao": "KAUS",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "recommended_action": "wait for source/timing freshness before treating replay noise as current",
            },
            {
                "icao": "KBKF",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
            },
        ],
    )

    rows = {(row["icao"], row["strategy"]): row for row in payload["rows"]}
    summary = payload["summary"]

    assert rows[("KAUS", "pre_peak_stall_upper_NO")]["timing_masked_repair_class"] == (
        "timing_masked_watch:strategy_above_candidate_quote_missing_after_window"
    )
    assert rows[("KBKF", "pre_peak_stall_upper_NO")]["timing_masked_repair_class"] == (
        "timing_masked_watch:source_context_replay_after_window"
    )
    assert rows[("KHOU", "pre_peak_stall_upper_NO")]["timing_masked_repair_class"] == (
        "timing_masked_watch:strategy_not_selected_by_preflip_alignment_after_window"
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:source_context_replay_after_window"
        and item["affected_icaos"] == ["KBKF"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:strategy_above_candidate_quote_missing_after_window"
        and item["affected_icaos"] == ["KAUS"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:strategy_not_selected_by_preflip_alignment_after_window"
        and item["affected_icaos"] == ["KHOU"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert summary["timing_masked_repair_class_counts"][
        "timing_masked_watch:strategy_above_candidate_quote_missing_after_window"
    ] == 1
    assert summary["timing_masked_repair_icaos_by_class"][
        "timing_masked_watch:strategy_above_candidate_quote_missing_after_window"
    ] == ["KAUS"]
    assert any(
        item["repair_class"] == "timing_masked_watch:strategy_above_candidate_quote_missing_after_window"
        and item["affected_icaos"] == ["KAUS"]
        and item["gap"] == "strategy_above_candidate_quote_missing_after_window"
        for item in summary["timing_masked_repair_details"]
    )


def test_timing_masked_source_runtime_wait_stays_source_led_before_model_quality_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=90,
                paper_permission="paper_blocked_by_signal_state",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="timing_too_early_preheat:cancelled",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="blocked_by_weather_brain_repair",
                current_brain_verdict="brain_blocked_source",
                current_source_trust="source_repair_required",
            )
        ],
        city_timing_rows=[
            {
                "icao": "KMIA",
                "timing_status": "preheat_watch_only",
                "recommended_action": "paper_watch_only_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KMIA",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": False,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_probability_too_low"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "KMIA",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]

    assert row["timing_masked_repair_class"] == "timing_masked_watch:source_runtime_repair_after_window"
    assert row["timing_masked_repair_next_action"] == (
        "wait for fresh in-window context or repair stale observed support before promotion"
    )
    assert any(
        item["repair_class"] == "timing_masked_watch:source_runtime_repair_after_window"
        and item["affected_icaos"] == ["KMIA"]
        and item["next_action"] == "wait for fresh in-window context or repair stale observed support before promotion"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_timing_masked_regime_replay_with_source_context_replay_stays_source_context_specific(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=19,
                paper_permission="paper_blocked_by_signal_state",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
                weather_brain_gate="strategy_without_bucket",
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
            )
        ],
        city_timing_rows=[
            {
                "icao": "SBGR",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "resolve TAF vs observed heating path before bucket judgment",
                "model_quality_only": False,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "regime_replay_with_timing_context",
                "resolution_class": "nocturnal_daymax_replay_required",
                "recommended_action": "resolve TAF vs observed heating path before bucket judgment",
            }
        ],
    )

    row = payload["rows"][0]
    summary = payload["summary"]

    assert row["timing_masked_repair_class"] == "timing_masked_watch:source_context_replay_after_window"
    assert row["timing_masked_repair_next_action"] == "resolve TAF vs observed heating path before bucket judgment"
    assert any(
        item["repair_class"] == "timing_masked_watch:source_context_replay_after_window"
        and item["affected_icaos"] == ["SBGR"]
        and item["next_action"] == "resolve TAF vs observed heating path before bucket judgment"
        for item in summary["strict_flow_repair_worklist"]
    )
