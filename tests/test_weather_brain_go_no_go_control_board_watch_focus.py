from __future__ import annotations

from pathlib import Path

from tests.weather_brain_go_no_go_control_board_fixtures import build


def test_go_no_go_surfaces_current_money_lane_watchlist_from_strict_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "KBKF",
                "city": "Denver",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_sim_weather_supported_soft",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "passed",
                "diagnostic_blocker_subclass": "passed",
                "strict_review_backlog_class": "soft_money_lane_evidence_wait_10_25_40",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "medium_weather_trust",
                "paper_timing_label": "too_early_preheat",
                "price_context_diagnostic_class": "ok",
                "price_context_repair_class": "ok",
                "preflip_candidate_next_bucket": 64,
                "preflip_primary_bucket": 63,
                "price_context_bucket_delta": 0,
                "price_context_primary_bucket_delta": 1,
                "source_diagnostic_class": "source_advisory_conflict",
                "timing_allowed_failure_class": "soft_money_lane_wait_closeout",
                "timing_allowed_core_repair_class": "wait_soft_closeout_before_core_promotion",
                "timing_allowed_next_repair": "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion",
                "blockers": ["not_strict_paper", "gate_not_allowed_for_strict_signal"],
            },
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_waiting_near_peak",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_waiting_near_peak_confirmation",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_bucket_hold_market_catchup",
                "current_source_trust": "bucket_hold_watch",
                "paper_timing_label": "waiting_near_peak_confirmation",
                "price_context_diagnostic_class": "strategy_above_candidate",
                "price_context_repair_class": "strategy_above_candidate_late_or_historical",
                "preflip_candidate_next_bucket": 21,
                "preflip_primary_bucket": 21,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_blocked_late",
                "price_context_bucket_delta": -1,
                "price_context_primary_bucket_delta": -1,
                "source_diagnostic_class": "source_advisory_conflict",
                "timing_allowed_failure_class": "other_strict_gate_block",
                "timing_allowed_core_repair_class": "inspect_other_core_gate_block",
                "timing_allowed_next_repair": "inspect blockers before changing any gate",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            },
            {
                "icao": "RJTT",
                "city": "Tokyo",
                "local_date": "2026-06-11",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_waiting_near_peak",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
            },
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    summary = payload["summary"]
    assert summary["current_money_lane_watch_icaos"] == ["SBGR", "KBKF"]
    assert summary["current_money_lane_watch_focus"] == [
        {
            "icao": "SBGR",
            "strategy": "pre_peak_stall_upper_NO",
            "local_date": "2026-06-12",
            "control_primary_blocker_class": "timing_waiting_near_peak_confirmation",
            "control_primary_next_action": "wait for near-peak confirmation before treating source/price repairs as current blockers",
            "control_secondary_blockers": [
                "fallback_probability_surface",
                "not_active_pre_flip_shape",
                "fragile_weather_context",
            ],
            "post_timing_primary_blocker_class": "probability_surface_repair_after_window",
            "post_timing_primary_next_action": "refresh model/Herbie probability surface before treating the row as promotion-ready",
            "post_timing_secondary_blockers": [
                "fallback_probability_surface",
                "fragile_weather_context",
            ],
        },
        {
            "icao": "KBKF",
            "strategy": "pre_peak_stall_upper_NO",
            "local_date": "2026-06-12",
            "control_primary_blocker_class": "timing_preheat_wait",
            "control_primary_next_action": "wait for local entry window before treating probability/weather repairs as current blockers",
            "control_secondary_blockers": [],
            "post_timing_primary_blocker_class": "pure_timing_wait",
            "post_timing_primary_next_action": "wait for the local entry window; no separate post-window repair is currently leading",
            "post_timing_secondary_blockers": [],
        },
    ]
    assert summary["current_money_lane_watch_post_timing_primary_counts"] == {
        "probability_surface_repair_after_window": 1,
        "pure_timing_wait": 1,
    }
    assert summary["current_money_lane_watch_post_timing_secondary_blocker_counts"] == {
        "fallback_probability_surface": 1,
        "fragile_weather_context": 1,
    }
    assert summary["current_money_lane_watch_post_timing_secondary_blocker_set_counts"] == {
        "fallback_probability_surface|fragile_weather_context": 1
    }
    assert summary["current_money_lane_watch_post_timing_repair_icaos"] == ["SBGR"]
    assert summary["current_money_lane_watch_pure_timing_wait_icaos"] == ["KBKF"]
    assert summary["current_money_lane_watch_zero_reason"] is None
    assert summary["current_money_lane_watch_zero_upstream_icaos"] == []
    assert summary["current_money_lane_watch_zero_next_action"] is None


def test_go_no_go_keeps_non_actionable_preflip_rows_out_of_generic_current_gate_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LFPB",
                "city": "Paris",
                "local_date": "2026-06-13",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "non_actionable_preflip_not_selected",
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_subclass": "brain_strategy_not_selected_by_preflip_alignment",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_contradicts_selected_bucket",
                "current_source_trust": "source_advisory_shadow",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "price_context_diagnostic_class": "strategy_not_selected_by_preflip_alignment",
                "price_context_repair_class": "strategy_not_selected_by_preflip_alignment",
                "preflip_candidate_next_bucket": 61,
                "preflip_primary_bucket": 60,
                "price_context_bucket_delta": -4,
                "price_context_primary_bucket_delta": -5,
                "source_diagnostic_class": "source_advisory_conflict",
                "timing_allowed_failure_class": "strategy_not_selected_by_preflip_alignment",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": "do not repair this paper row first; preflip selected a different strategy bucket",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LFPB",
                "row_state": "observe_blocked",
                "primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
                "blockers": [
                    {"blocker": "strategy_not_money_lane"},
                    {"blocker": "missing_candidate_bucket"},
                ],
            }
        ],
    )

    summary = payload["summary"]
    assert summary["current_money_lane_watch_icaos"] == ["LFPB"]
    assert summary["current_money_lane_watch_focus"] == [
        {
            "icao": "LFPB",
            "strategy": "pre_peak_stall_upper_NO",
            "local_date": "2026-06-13",
            "control_primary_blocker_class": "non_actionable_preflip_not_selected_current",
            "control_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "control_secondary_blockers": ["strategy_not_money_lane", "missing_candidate_bucket"],
            "post_timing_primary_blocker_class": "strategy_not_selected_by_preflip_alignment",
            "post_timing_primary_next_action": "do not repair this paper row first; preflip selected a different strategy bucket",
            "post_timing_secondary_blockers": ["strategy_not_money_lane", "missing_candidate_bucket"],
            "post_timing_deferred_repair_class": "strategy_mismatch_deferred_candidate_bucket",
            "post_timing_deferred_repair_next_action": "if alignment later matters, wait for the candidate bucket to form clearly before treating the row as promotion-ready",
        }
    ]
    assert summary["current_money_lane_watch_current_primary_counts"] == {
        "non_actionable_preflip_not_selected_current": 1
    }
    assert summary["current_money_lane_watch_current_detail_counts"] == {
        "non_actionable_preflip_not_selected_current": 1
    }
    assert summary["current_money_lane_watch_post_timing_primary_counts"] == {}
    assert summary["current_money_lane_watchlist"][0]["control_primary_blocker_class"] == (
        "non_actionable_preflip_not_selected_current"
    )
    assert summary["current_money_lane_watchlist"][0]["post_timing_primary_blocker_class"] == (
        "strategy_not_selected_by_preflip_alignment"
    )
    assert summary["current_money_lane_watchlist"][0]["post_timing_deferred_repair_class"] == (
        "strategy_mismatch_deferred_candidate_bucket"
    )


def test_go_no_go_keeps_current_core_market_rows_out_of_generic_current_gate_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "core_market",
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_uncertain",
                "current_source_trust": "low_or_watch_weather_trust",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "price_context_diagnostic_class": "strategy_above_candidate",
                "price_context_repair_class": "strategy_above_candidate_current",
                "preflip_candidate_next_bucket": 24,
                "preflip_primary_bucket": 23,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_core_confidence": "core_confidence_low",
                "price_context_bucket_delta": -1,
                "price_context_primary_bucket_delta": -2,
                "source_diagnostic_class": "clean_source",
                "source_repair_class": "clean_source",
                "timing_allowed_failure_class": "core_probability_too_low",
                "timing_allowed_core_repair_class": "core_probability_repair_needed",
                "timing_allowed_next_repair": "improve core/market confirmation before strict review; do not weaken TG gate",
                "blockers": ["not_strict_paper", "diagnostic_not_passed", "gate_not_allowed_for_strict_signal"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "LTFM",
                "row_state": "blocked_pre_flip",
                "primary_next_action": "improve core/market confirmation before strict review; do not weaken TG gate",
                "blockers": [
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    summary = payload["summary"]
    assert summary["current_money_lane_watch_icaos"] == ["LTFM"]
    assert summary["current_money_lane_watch_focus"] == [
        {
            "icao": "LTFM",
            "strategy": "pre_peak_stall_upper_NO",
            "local_date": "2026-06-14",
            "control_primary_blocker_class": "core_market_confirmation_gap_current",
            "control_primary_next_action": "improve core/market confirmation before strict review; do not weaken TG gate",
            "control_secondary_blockers": [
                "strategy_core_not_ready",
                "core_market_not_confirming_strategy",
                "core_probability_too_low",
            ],
            "post_timing_primary_blocker_class": "core_market_confirmation_gap_current",
            "post_timing_primary_next_action": "improve core/market confirmation before strict review; do not weaken TG gate",
            "post_timing_secondary_blockers": [
                "strategy_core_not_ready",
                "core_market_not_confirming_strategy",
                "core_probability_too_low",
            ],
        }
    ]
    assert summary["current_money_lane_watch_current_primary_counts"] == {
        "core_market_confirmation_gap_current": 1
    }
    assert summary["current_money_lane_watch_current_detail_counts"] == {
        "core_market_confirmation_gap_current": 1
    }
    assert summary["current_money_lane_watchlist"][0]["control_primary_blocker_class"] == (
        "core_market_confirmation_gap_current"
    )
    assert summary["current_money_lane_watchlist"][0]["post_timing_primary_blocker_class"] == (
        "core_market_confirmation_gap_current"
    )


def test_go_no_go_watchlist_falls_back_to_strict_row_telegram_fields_when_blocker_board_is_missing(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-12",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_waiting_near_peak",
                "strict_paper_signal_candidate": False,
                "effective_flow_blocker_class": "timing",
                "diagnostic_blocker_class": "timing",
                "diagnostic_blocker_subclass": "timing_waiting_near_peak_confirmation",
                "strict_review_backlog_class": "not_passed_diagnostic",
                "current_brain_verdict": "brain_bucket_hold_market_catchup",
                "current_source_trust": "bucket_hold_watch",
                "paper_timing_label": "waiting_near_peak_confirmation",
                "price_context_diagnostic_class": "strategy_above_candidate",
                "price_context_repair_class": "strategy_above_candidate_late_or_historical",
                "preflip_candidate_next_bucket": 21,
                "preflip_primary_bucket": 21,
                "preflip_candidate_probability_method": "fallback_forecast_bucket_normal",
                "preflip_candidate_core_confidence": "core_blocked_late",
                "price_context_bucket_delta": -1,
                "price_context_primary_bucket_delta": -1,
                "source_diagnostic_class": "source_advisory_conflict",
                "timing_allowed_failure_class": "other_strict_gate_block",
                "timing_allowed_core_repair_class": "inspect_other_core_gate_block",
                "timing_allowed_next_repair": "inspect blockers before changing any gate",
                "telegram_row_state": "observe_blocked",
                "telegram_primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "telegram_blockers": ["fallback_probability_surface", "not_active_pre_flip_shape", "fragile_weather_context"],
                "telegram_fragile_weather_context": True,
                "telegram_fallback_probability_surface": True,
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[],
    )

    summary = payload["summary"]
    assert summary["current_money_lane_watch_icaos"] == ["SBGR"]
    assert summary["current_money_lane_watchlist"][0]["telegram_row_state"] == "observe_blocked"
    assert summary["current_money_lane_watchlist"][0]["telegram_primary_next_action"] == "keep fragile heating/weather rows in review until truth/evidence confirms them"
    assert summary["current_money_lane_watchlist"][0]["telegram_blockers"] == [
        "fallback_probability_surface",
        "not_active_pre_flip_shape",
        "fragile_weather_context",
    ]
    assert summary["current_money_lane_watchlist"][0]["telegram_fragile_weather_context"] is True
    assert summary["current_money_lane_watchlist"][0]["telegram_fallback_probability_surface"] is True
    assert summary["current_money_lane_watchlist"][0]["control_primary_blocker_class"] == "timing_waiting_near_peak_confirmation"
    assert summary["current_money_lane_watchlist"][0]["control_primary_next_action"] == (
        "wait for near-peak confirmation before treating source/price repairs as current blockers"
    )
    assert summary["current_money_lane_watchlist"][0]["post_timing_primary_blocker_class"] == "probability_surface_repair_after_window"
    assert summary["current_money_lane_watchlist"][0]["post_timing_primary_next_action"] == (
        "refresh model/Herbie probability surface before treating the row as promotion-ready"
    )


def test_go_no_go_watchlist_treats_core_market_diagnostic_as_current_even_without_effective_flow_field(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "core_market",
                "diagnostic_blocker_subclass": "core_market_not_confirming_strategy",
                "diagnostic_blocker_reason_group": "core_market_not_confirming_strategy",
                "current_brain_verdict": "brain_uncertain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "weather_brain_gate": "strategy_contradicts_weather_brain",
                "preflip_candidate_next_bucket": 14,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        source_rows=[
            {
                "icao": "SAEZ",
                "source_hard_repair_required": False,
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "source_alert_scope": "watch_or_advisory_no_hard_source",
                "source_replay_priority": "watch",
                "recommended_action": "keep conditional until source truth sample grows",
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "row_state": "observe_blocked",
                "primary_next_action": "repair upstream strategy/core confirmation before Telegram",
                "blockers": [
                    {"blocker": "strategy_core_not_ready"},
                    {"blocker": "core_market_not_confirming_strategy"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "core_market_confirmation_gap_current"
    assert row["post_timing_primary_blocker_class"] == "core_market_confirmation_gap_current"
    assert row["control_secondary_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]


def test_go_no_go_watchlist_keeps_non_actionable_quote_gap_in_review_only_low_core_bridge_current(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "brain",
                "effective_flow_blocker_class": "bucket_alignment",
                "current_brain_verdict": "brain_uncertain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "price_diagnostic_class": "defaulted_price",
                "price_relevance_class": "non_actionable:defaulted_price",
                "price_required_for_strict_watch": False,
                "price_context_diagnostic_class": "strategy_above_candidate_quote_missing",
                "price_context_repair_class": "strategy_above_candidate_quote_missing_current",
                "price_context_market_status": "candidate_not_quoted",
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "preflip_candidate_core_probability": 0.209952,
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "row_state": "review_only",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "review_only_low_core_bridge_current"
    assert row["control_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )
    assert row["post_timing_primary_blocker_class"] == "review_only_low_core_bridge_current"
    assert row["post_timing_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )
    assert row["control_secondary_blockers"] == [
        "review_only_low_core_bridge",
        "core_probability_too_low",
    ]


def test_go_no_go_watchlist_keeps_model_quality_bridge_current_without_price_fields(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        paper_rows=[],
        strict_signal_rows=[
            {
                "icao": "SAEZ",
                "city": "Buenos Aires",
                "local_date": "2026-06-16",
                "strategy": "pre_peak_stall_upper_NO",
                "paper_permission": "paper_blocked_by_weather_brain",
                "strict_paper_signal_candidate": False,
                "diagnostic_blocker_class": "brain",
                "diagnostic_blocker_reason_group": "strategy_bucket_not_primary_or_runner",
                "current_brain_verdict": "brain_uncertain",
                "paper_timing_label": "entry_window",
                "city_timing_status": "entry_window",
                "preflip_candidate_market_verdict": "core_probability_too_low",
                "preflip_candidate_probability_method": "herbie_probability_surface",
                "blockers": ["not_strict_paper", "diagnostic_not_passed"],
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "row_state": "review_only",
                "primary_next_action": "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
                "model_quality_only": True,
                "preflip_model_quality_only": True,
                "blockers": [
                    {"blocker": "review_only_low_core_bridge"},
                    {"blocker": "core_probability_too_low"},
                ],
            }
        ],
    )

    row = payload["summary"]["current_money_lane_watchlist"][0]
    assert row["control_primary_blocker_class"] == "review_only_low_core_bridge_current"
    assert row["post_timing_primary_blocker_class"] == "review_only_low_core_bridge_current"
    assert row["control_primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )
