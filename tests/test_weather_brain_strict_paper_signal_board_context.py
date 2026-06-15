from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


def test_strict_board_joins_telegram_fragile_weather_context_for_sbgr(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                entry_price=0.5,
                entry_price_raw=None,
                entry_price_defaulted=True,
                entry_price_source="default_entry_price",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_late_context",
                current_source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-08",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-08",
                candidate_next_bucket=22,
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_yes_price": 0.435,
                    "candidate_market_no_price": 0.565,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["telegram_row_state"] == "observe_blocked"
    assert row["telegram_primary_next_action"] == "keep fragile heating/weather rows in review until truth/evidence confirms them"
    assert row["telegram_blockers"] == ["fallback_probability_surface", "not_in_entry_window", "fragile_weather_context"]
    assert row["telegram_fragile_weather_context"] is True
    assert row["preflip_model_quality_only"] is None
    assert row["telegram_preflip_model_quality_only"] is None
    assert row["telegram_model_quality_only"] is None
    assert row["preflip_candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert row["preflip_candidate_core_confidence"] == "core_blocked_late"


def test_strict_board_merges_go_no_go_focus_fields_for_sbgr_source_preference_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                paper_timing_label="too_early_preheat",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_late_context",
                current_brain_verdict="brain_late_context",
                current_source_trust="late_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-08",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep TG suppressed while source preference remains review-only",
                "blockers": [
                    {"blocker": "source_context_replay"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
                "root_cause": "taf_conflict",
                "components": ["taf_vs_observed_conflict"],
                "source_alert_scope": "quality_repair_no_current_signal_exposure",
                "source_replay_priority": "P1",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["control_primary_blocker_class"] == "timing_preheat_wait"
    assert row["control_primary_next_action"] == (
        "wait for local entry window before treating probability/weather repairs as current blockers"
    )
    assert row["post_timing_primary_blocker_class"] == "source_preference_review_ready_after_window"
    assert row["post_timing_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert "source_preference_review_ready" in row["post_timing_secondary_blockers"]
    assert "fragile_weather_context" in row["post_timing_secondary_blockers"]


def test_strict_board_inherits_single_same_day_city_blocker_when_candidate_missing_and_strategy_mismatched(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-15",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=19,
                paper_timing_label="watch_only",
                weather_brain_gate="strategy_without_bucket",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_watch_only:cancelled",
                diagnostic_blocker_reason_group="timing_watch_only:cancelled",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-15",
                "strategy": "printed_bucket_market_lag_v2",
                "row_state": "observe_blocked",
                "primary_next_action": "operator_review_source_preference_keep_tg_suppressed",
                "blockers": [
                    {"blocker": "source_preference_review_ready"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "signal_state_not_active"},
                    {"blocker": "not_in_entry_window"},
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-15",
                primary_bucket=19,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                alert_status="observe_only",
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled", "reasons": ["no_next_threshold_runner"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["telegram_row_state"] == "observe_blocked"
    assert row["telegram_primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["telegram_blockers"] == [
        "source_preference_review_ready",
        "not_active_pre_flip_shape",
        "signal_state_not_active",
        "not_in_entry_window",
        "strategy_core_not_ready",
        "fragile_weather_context",
    ]


def test_strict_board_matches_telegram_rows_by_icao_date_and_strategy(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=36,
                paper_permission="paper_blocked_by_signal_state",
            ),
            paper_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=37,
                paper_permission="paper_blocked_by_signal_state",
            ),
        ],
        telegram_blocker_rows=[
            {
                "icao": "OPKC",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "review_only_low_core_bridge"},
                ],
            }
        ],
    )

    rows = {(row["icao"], row["strategy"]): row for row in payload["rows"]}
    matched = rows[("OPKC", "pre_peak_stall_upper_NO")]
    unmatched = rows[("OPKC", "printed_bucket_market_lag_v2")]

    assert matched["telegram_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )
    assert matched["telegram_blockers"] == [
        "fallback_probability_surface",
        "review_only_low_core_bridge",
    ]
    assert unmatched["telegram_primary_next_action"] is None
    assert unmatched["telegram_blockers"] == []


def test_strict_board_suppresses_model_quality_only_when_price_context_overrides_it(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLGA",
                city="NYC / LaGuardia",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                entry_price=0.012,
                entry_price_raw=0.012,
                entry_price_defaulted=False,
                entry_price_source="strategy_price",
                paper_permission="paper_blocked_by_signal_state",
                paper_timing_label="too_early_preheat",
                weather_brain_gate="strategy_contradicts_weather_brain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="no_strategy_bucket_alignment_and_core_market_not_confirming",
                city_timing_status="preheat_wait",
                city_timing_tg_allowed=False,
                brain_verdict="brain_uncertain",
                current_brain_verdict="brain_uncertain",
                current_source_trust="low_or_watch_weather_trust",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "KLGA",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "raise core probability quality before TG; do not bridge thin probability blindly",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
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
                icao="KLGA",
                local_date="2026-06-14",
                candidate_next_bucket=87,
                primary_bucket=86,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="missing_strategy_bucket",
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_yes_price": 0.265,
                    "candidate_market_no_price": 0.735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "KLGA",
                "local_time": "2026-06-14T07:50:00-04:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["price_context_diagnostic_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["price_context_repair_class"] == "strategy_not_selected_by_preflip_alignment"
    assert row["telegram_fallback_probability_surface"] is True
    assert row["telegram_model_quality_only_upstream"] is True
    assert row["telegram_model_quality_only"] is False
    assert row["telegram_model_quality_only_override_reason"] == (
        "price_context_override:strategy_not_selected_by_preflip_alignment"
    )
    summary = payload["summary"]
    assert summary["telegram_model_quality_only_upstream_rows"] == 1
    assert summary["telegram_model_quality_only_rows"] == 0
    assert summary["telegram_model_quality_only_suppressed_icaos"] == ["KLGA"]
    assert summary["telegram_model_quality_only_override_reason_counts"] == {
        "price_context_override:strategy_not_selected_by_preflip_alignment": 1
    }
    assert summary["telegram_model_quality_only_suppressed_details"] == [
        {
            "icao": "KLGA",
            "local_date": "2026-06-14",
            "strategy": "pre_peak_stall_upper_NO",
            "paper_timing_label": "too_early_preheat",
            "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
            "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
            "telegram_model_quality_only_override_reason": (
                "price_context_override:strategy_not_selected_by_preflip_alignment"
            ),
        }
    ]
