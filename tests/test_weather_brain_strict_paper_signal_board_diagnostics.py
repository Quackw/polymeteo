from __future__ import annotations

import sys
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board
from scripts.weather_brain_strict_flow_repair_worklist import strict_flow_repair_worklist

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import (
    build,
    paper_row,
    preflip_row,
    write_json,
)


def test_active_effective_flow_worklist_refines_current_core_market_bucket_mismatch() -> None:
    worklist = strict_flow_repair_worklist(
        out_rows=[
            {
                "icao": "OPKC",
                "effective_flow_blocker_class": "core_market",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "align paper strategy bucket with current preflip candidate bucket before strict review",
            }
        ],
        timing_allowed_non_candidate_rows=[],
        candidates=[],
        city_timing_summary={},
        price_default_operator={},
        defaulted_price_rows=[],
    )

    assert any(
        item["repair_class"] == "active_effective_flow:candidate_bucket_mismatch_current"
        and item["gap"] == "candidate_bucket_mismatch_current"
        and item["affected_icaos"] == ["OPKC"]
        and item["next_action"] == "align paper strategy bucket with current preflip candidate bucket before strict review"
        for item in worklist
    )
    assert not any(
        item["repair_class"] == "active_effective_flow:core_market"
        for item in worklist
    )

def test_runner_supported_gate_is_not_strict_tg_candidate_even_if_permission_drifted(tmp_path: Path) -> None:
    payload = build(tmp_path, [paper_row(weather_brain_gate="weather_brain_runner_supported")])

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "gate_not_allowed_for_strict_signal" in row["blockers"]


def test_defaulted_price_blocks_operator_watch_candidate(tmp_path: Path) -> None:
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
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "price_defaulted_or_missing" in row["blockers"]
    assert row["price_diagnostic_class"] == "defaulted_price"
    assert row["price_relevance_class"] == "gate_relevant:defaulted_price"
    assert row["price_required_for_strict_watch"] is True
    assert payload["summary"]["by_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["by_price_relevance_class"] == {"gate_relevant:defaulted_price": 1}
    assert payload["summary"]["by_required_price_diagnostic_class"] == {"defaulted_price": 1}
    assert payload["summary"]["price_default_bottleneck_status"] == "active_gate_relevant_price_blocks"
    assert payload["summary"]["price_default_operator_status"] == "active_strict_price_bottleneck"
    assert "repair quote linkage" in payload["summary"]["price_default_operator_interpretation"]
    assert payload["summary"]["price_default_diagnostic_actions"] == [
        {
            "context": "missing_preflip_snapshot_current",
            "rows": 1,
            "severity": "P2",
            "next_action": "restore current preflip snapshot coverage for this city/date",
        }
    ]
    assert payload["summary"]["price_defaulted_rows"] == 1
    assert payload["summary"]["price_defaulted_gate_relevant_rows"] == 1
    assert payload["summary"]["by_defaulted_price_context"] == {"missing_preflip_city_snapshot": 1}
    assert payload["summary"]["price_blocker_icaos"] == ["NZWN"]
    assert row["entry_price_effective"] == 0.5
    assert row["entry_price_raw"] is None
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"
    assert row["price_context_diagnostic_class"] == "missing_preflip_city_snapshot"


def test_unknown_timing_blocks_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_timing_label="unknown",
                diagnostic_blocker_subclass="timing_unknown:active",
                diagnostic_blocker_reason_group="timing_unknown:active",
            )
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert "timing_not_entry_window:unknown" in row["blockers"]
    assert row["diagnostic_blocker_subclass"] == "timing_unknown:active"
    assert payload["summary"]["by_diagnostic_blocker_subclass"] == {"timing_unknown:active": 1}
    assert payload["summary"]["by_diagnostic_blocker_reason_group"] == {"timing_unknown:active": 1}


def test_timing_allowed_city_without_strict_candidate_is_reported_as_gate_problem(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(paper_permission="paper_sim_weather_supported_soft")],
        preflip_rows=[preflip_row()],
        city_timing_rows=[
            {
                "icao": "NZWN",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={
            "by_timing_status": {"entry_window": 1},
            "currently_tg_timing_allowed_icaos": ["NZWN"],
            "post_close_block_icaos": [],
            "preheat_wait_icaos": [],
        },
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["city_timing_status"] == "entry_window"
    assert row["city_timing_tg_allowed"] is True
    assert row["effective_flow_blocker_subclass"] == "passed"
    assert row["effective_next_action"] == "collect paper closeout evidence before promotion; no TG/live promotion"
    assert summary["by_city_timing_status"] == {"entry_window": 1}
    assert summary["currently_tg_timing_allowed_icaos"] == ["NZWN"]
    assert summary["timing_operator_status"] == "entry_window_exists_but_no_strict_candidate"
    assert "do not weaken TG timing gate" in summary["timing_operator_next_action"]
    assert summary["timing_allowed_non_candidate_rows"] == 1
    assert summary["timing_allowed_non_candidate_by_permission"] == {"paper_sim_weather_supported_soft": 1}
    assert summary["timing_allowed_non_candidate_by_gate"] == {"weather_brain_primary_aligned": 1}
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {
        "paper_permission_not_strict": 1
    }
    assert summary["timing_allowed_non_candidate_by_factor"] == {"permission_not_strict": 1}
    assert summary["timing_allowed_non_candidate_details"] == [
        {
            "icao": "NZWN",
            "city": "Wellington",
            "strategy": "confirmed_bucket_lag",
            "side": "YES",
            "strategy_bucket": 16,
            "entry_price_raw": 0.17,
            "paper_permission": "paper_sim_weather_supported_soft",
            "paper_timing_label": "entry_window",
            "diagnostic_blocker_class": "passed",
            "diagnostic_blocker_subclass": "passed",
            "weather_brain_gate": "weather_brain_primary_aligned",
            "brain_verdict": None,
            "current_brain_verdict": None,
            "current_source_trust": None,
            "source_diagnostic_class": "source_check_unavailable",
            "source_repair_class": "source_check_unavailable",
            "preflip_candidate_next_bucket": 16,
            "preflip_primary_bucket": None,
            "price_context_repair_class": "ok",
            "price_context_bucket_delta": 0,
            "price_context_primary_bucket_delta": None,
            "preflip_candidate_core_probability": None,
            "preflip_candidate_market_verdict": None,
            "preflip_candidate_market_yes_price": 0.17,
            "preflip_candidate_market_no_price": 0.83,
            "timing_allowed_failure_class": "paper_permission_not_strict",
            "timing_allowed_failure_factors": ["permission_not_strict"],
            "timing_allowed_next_repair": "collect paper closeout evidence before promotion; no TG/live promotion",
            "timing_allowed_core_repair_class": "collect_paper_evidence_before_promotion",
            "timing_allowed_core_confirmation_gap": "permission_not_strict",
            "timing_allowed_core_repair_next_action": "keep paper-only until closed evidence supports strict-review promotion",
            "underlying_repair_class": "passed",
            "strict_review_backlog_candidate": False,
            "promotion_next_action": "keep soft-only; class is not a clean money-lane NO evidence row",
            "blockers": ["not_strict_paper"],
        }
    ]
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "collect_paper_evidence_before_promotion": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {"permission_not_strict": 1}


def test_effective_flow_blocker_uses_city_timing_without_overwriting_raw_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EDDM",
                city="Munich",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
            paper_row(
                icao="CYYZ",
                city="Toronto",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            ),
        ],
        city_timing_rows=[
            {
                "icao": "EDDM",
                "timing_status": "post_close_block",
                "recommended_action": "late_watch_only_no_tg",
                "tg_timing_allowed": False,
            },
            {
                "icao": "CYYZ",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            },
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["CYYZ"]},
    )

    rows = {row["icao"]: row for row in payload["rows"]}
    assert rows["EDDM"]["diagnostic_blocker_class"] == "brain"
    assert rows["EDDM"]["effective_flow_blocker_class"] == "timing"
    assert rows["EDDM"]["underlying_repair_class"] == "brain_shadow_historical_or_timing"
    assert rows["CYYZ"]["diagnostic_blocker_class"] == "brain"
    assert rows["CYYZ"]["effective_flow_blocker_class"] == "brain"
    assert rows["CYYZ"]["underlying_repair_class"] == "brain_active_current_confirmation"
    assert payload["summary"]["by_diagnostic_blocker_class"] == {"brain": 2}


def test_effective_next_action_uses_city_timing_when_timing_masks_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLGA",
                city="New York",
                paper_permission="paper_sim_weather_supported_soft",
                diagnostic_blocker_class="passed",
                diagnostic_blocker_subclass="passed",
                diagnostic_blocker_reason_group="passed",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLGA",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["effective_flow_blocker_class"] == "timing"
    assert row["effective_flow_blocker_subclass"] == "city_timing:preheat_wait"
    assert row["effective_next_action"] == "wait_preheat"
    assert payload["summary"]["by_effective_flow_blocker_class"] == {"timing": 1}


def test_timing_masked_row_keeps_post_window_telegram_blockers_visible(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=19,
                paper_permission="paper_blocked_by_signal_state",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
                weather_brain_gate="strategy_without_bucket",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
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
                "local_date": "2026-06-14",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["effective_flow_blocker_class"] == "timing"
    assert row["effective_flow_blocker_subclass"] == "city_timing:preheat_wait"
    assert row["timing_masked_post_window_blockers"] == [
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
    ]
    assert row["effective_next_action"] == "wait_preheat"
    assert payload["summary"]["timing_masked_rows"] == 1
    assert payload["summary"]["timing_masked_post_window_by_blocker"] == {
        "strategy_core_not_ready": 1,
        "fragile_weather_context": 1,
        "missing_candidate_bucket": 1,
    }
    assert payload["summary"]["timing_masked_post_window_by_blocker_set"] == {
        "strategy_core_not_ready|fragile_weather_context|missing_candidate_bucket": 1
    }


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

    rows = {
        (row["icao"], row["strategy"]): row
        for row in payload["rows"]
    }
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
        item["repair_class"]
        == "timing_masked_watch:model_quality_probability_surface_fragile_after_window"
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


def test_effective_next_action_for_passed_non_candidate_can_fall_back_to_telegram_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="FACT",
                city="Cape Town",
                paper_permission="paper_sim_weather_supported_soft",
                diagnostic_blocker_class="passed",
                diagnostic_blocker_subclass="passed",
                diagnostic_blocker_reason_group="passed",
                paper_timing_label="watch_only",
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "FACT",
                "local_date": "2026-06-08",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["effective_flow_blocker_class"] == "passed"
    assert row["effective_next_action"] == "keep soft-only; class is not a clean money-lane NO evidence row"


def test_effective_flow_blocker_marks_stale_local_date_rows_as_historical(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-08",
                paper_permission="paper_blocked_by_weather_brain",
                diagnostic_blocker_class="brain",
                diagnostic_blocker_subclass="brain_strategy_contradicts_weather_brain",
                diagnostic_blocker_reason_group="strategy_bucket_not_primary_or_runner",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        city_timing_rows=[
            {
                "icao": "CYYZ",
                "local_time": "2026-06-09T12:46:58-04:00",
                "timing_status": "sniper_window_watch",
                "recommended_action": "local_window_open_need_core_confirmation",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["city_timing_local_date"] == "2026-06-09"
    assert row["effective_flow_blocker_class"] == "historical_local_date"
    assert row["underlying_repair_class"] == "brain_shadow_historical_or_timing"
    assert payload["summary"]["by_effective_flow_blocker_class"] == {"historical_local_date": 1}


def test_preheat_wait_is_waiting_condition_not_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [],
        city_timing_summary={
            "by_timing_status": {"preheat_wait": 2},
            "currently_tg_timing_allowed_icaos": [],
            "preheat_wait_icaos": ["HKO", "NZWN"],
            "post_close_block_icaos": [],
        },
    )

    summary = payload["summary"]
    assert summary["strict_paper_signal_candidates"] == 0
    assert summary["timing_operator_status"] == "waiting_for_next_entry_windows"
    assert any(
        item["repair_class"] == "waiting_condition:preheat_wait"
        and item["priority"] == "INFO"
        and item["affected_icaos"] == ["HKO", "NZWN"]
        for item in summary["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "timing:preheat_wait"
        for item in summary["strict_flow_repair_worklist"]
    )


def test_timing_allowed_soft_money_lane_reports_closeout_and_core_low_factors(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                strategy_bucket=25,
                entry_price=0.715,
                entry_price_raw=0.715,
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=25,
                primary_bucket=24,
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.285,
                    "candidate_market_no_price": 0.715,
                    "market_compare_status": "market_watching_candidate",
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
        city_timing_summary={
            "by_timing_status": {"entry_window": 1},
            "currently_tg_timing_allowed_icaos": ["NZWN"],
        },
    )

    row = payload["rows"][0]
    summary = payload["summary"]
    assert row["timing_allowed_failure_class"] == "soft_money_lane_wait_closeout"
    assert row["timing_allowed_core_repair_class"] == "core_probability_repair_needed"
    assert row["timing_allowed_core_confirmation_gap"] == "core_probability_low:0.243735"
    assert "core_vs_market probability surface" in row["timing_allowed_core_repair_next_action"]
    assert row["timing_allowed_failure_factors"] == [
        "brain:brain_uncertain",
        "core_probability_low",
        "gate:runner_visible_but_brain_uncertain",
        "market:core_probability_too_low",
        "no_price_not_cheap",
        "permission_not_strict",
    ]
    assert "10/25/40 closed rows" in row["timing_allowed_next_repair"]
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {
        "soft_money_lane_wait_closeout": 1
    }
    assert summary["timing_allowed_non_candidate_by_factor"]["core_probability_low"] == 1
    assert summary["timing_allowed_non_candidate_by_factor"]["no_price_not_cheap"] == 1
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "core_probability_repair_needed": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {
        "core_probability_low:0.243735": 1
    }


def test_timing_allowed_source_advisory_prioritizes_source_repair_before_core(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row()],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
        preflip_rows=[preflip_row()],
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
    summary = payload["summary"]
    assert row["timing_allowed_failure_class"] == "source_not_clean_for_strict"
    assert row["timing_allowed_core_repair_class"] == "repair_source_before_core_promotion"
    assert row["timing_allowed_core_confirmation_gap"] == "source:source_advisory_conflict"
    assert "before treating core probability" in row["timing_allowed_core_repair_next_action"]
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "repair_source_before_core_promotion": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {
        "source:source_advisory_conflict": 1
    }


def test_timing_allowed_after_fact_market_moved_prioritizes_after_fact_over_core_low(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_blocked_after_fact_market_moved",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                strategy_bucket=72,
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_after_fact_market_moved",
                diagnostic_blocker_reason_group="after_fact_market_already_moved",
                entry_price=0.91,
                entry_price_raw=0.91,
            )
        ],
        preflip_rows=[
            preflip_row(
                candidate_next_bucket=72,
                primary_bucket=71,
                market_comparison={
                    "candidate_core_probability": 0.229068,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.09,
                    "candidate_market_no_price": 0.91,
                    "market_compare_status": "market_leaning_to_candidate",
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
    summary = payload["summary"]
    assert row["timing_allowed_failure_class"] == "after_fact_market_moved"
    assert row["timing_allowed_core_repair_class"] == "after_fact_market_moved_review_only"
    assert row["timing_allowed_core_confirmation_gap"] == "after_fact_market_moved"
    assert "fresher/cheaper" in row["timing_allowed_next_repair"]
    assert "fresher/cheaper" in row["timing_allowed_core_repair_next_action"]
    assert "after_fact_market_moved" in row["timing_allowed_failure_factors"]
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {
        "after_fact_market_moved": 1
    }
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "after_fact_market_moved_review_only": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {
        "after_fact_market_moved": 1
    }


def test_strict_row_normalizes_source_preference_review_ready_telegram_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "source_hard_repair_required": False,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["source_runtime_resolution_class"] == "source_preference_review_ready"
    assert row["telegram_blockers_raw"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    ]
    assert row["telegram_blockers"] == [
        "source_preference_review_ready",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "review_only_low_core_bridge",
        "fragile_weather_context",
    ]


def test_strict_row_keeps_hard_source_repair_even_when_resolution_is_review_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                paper_permission="paper_blocked_by_signal_state",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                paper_timing_label="watch_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "model_quality_only": False,
                "blockers": [
                    {"blocker": "source_repair_required"},
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "hard_source_background_repair",
                "resolution_class": "source_preference_review_ready",
                "source_hard_repair_required": True,
                "source_alert_scope": "watch_or_advisory_no_hard_source",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_runtime_resolution_class"] == "source_preference_review_ready"
    assert row["telegram_blockers_raw"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "fragile_weather_context",
    ]
    assert row["telegram_blockers"] == [
        "source_repair_required",
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "fragile_weather_context",
    ]
