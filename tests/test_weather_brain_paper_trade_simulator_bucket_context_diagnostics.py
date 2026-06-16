from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import alignment_row, build, decision_row, preflip_row


def test_entry_window_bucket_mismatch_is_bucket_alignment_not_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLAX",
                city="Los Angeles",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=72,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                local_date="2026-06-09",
                primary_bucket=76,
                candidate_next_bucket=77,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                alert_status="observe_only",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
                market_comparison={
                    "candidate_market_yes_price": 0.0065,
                    "candidate_market_no_price": 0.9935,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["diagnostic_blocker_subclass"] == "bucket_alignment:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert row["preflip_bucket_used_for_link"] == 77
    assert row["preflip_bucket_used_source"] == "runner_next"
    assert row["preflip_bucket_link_status"] == "strategy_above_candidate"


def test_directional_strategy_bucket_preserves_paper_diagnostic_without_strict_promotion(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KORD",
                city="Chicago",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=86,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KORD",
                local_date="2026-06-09",
                primary_bucket=81,
                candidate_next_bucket=86,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=86,
                alert_status="pre_flip_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["entry_window_strategy:pre_peak_stall_upper_NO"]},
                market_comparison={
                    "candidate_market_yes_price": 0.24,
                    "candidate_market_no_price": 0.76,
                    "candidate_core_probability": 0.24,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_bucket_used_for_link"] == 86
    assert row["preflip_bucket_used_source"] == "directional_strategy_bucket"
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["entry_price_raw"] == 0.76
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_aligned_strategy_bucket_keeps_linked_candidate_probability_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-14",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=24,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-14",
                primary_bucket=23,
                candidate_next_bucket=24,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                strategy_alignment_bucket=24,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                signal_state={"status": "cancelled", "reasons": ["strategy_core_not_ready"]},
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215686,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_verdict": "core_context_only",
                },
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215686,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_verdict": "core_context_only",
                },
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "primary_market_yes_price": 0.0025,
                },
                model_quality_only=False,
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
                "model_quality_only": False,
                "preflip_model_quality_only": False,
                "blockers": [
                    {"blocker": "not_active_pre_flip_shape"},
                    {"blocker": "candidate_core_not_ready"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["preflip_candidate_core_probability"] == 0.215686
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_core_confidence"] == "core_blocked_late"
    assert row["preflip_candidate_market_verdict"] == "core_context_only"
    assert row["preflip_candidate_market_yes_price"] == 0.0005
    assert row["preflip_candidate_market_no_price"] == 0.9995
    assert row["telegram_fragile_weather_context"] is True


def test_weather_brain_block_without_trade_price_is_brain_not_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LFPG",
                city="Paris",
                local_date="2026-06-09",
                strategy="thermal_missing_identity",
                side="WAIT",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="blocked_by_city_profile_upper_chase_caution",
                brain_verdict="brain_profile_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "brain_gate:blocked_by_city_profile_upper_chase_caution"
    assert row["diagnostic_blocker_reason_group"] == "brain_gate:blocked_by_city_profile_upper_chase_caution"


def test_strategy_alignment_market_snapshot_drives_core_probability_watch_focus(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=82,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                primary_bucket=72,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                strategy_alignment_bucket=82,
                alert_status="observe_only",
                entry_timing_state="watch_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_uncertain"]},
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                    "candidate_market_verdict": None,
                    "candidate_probability_method": None,
                },
                strategy_alignment_market_comparison={
                    "candidate_core_bucket_posture": "broad_or_uncertain",
                    "candidate_core_confidence": "core_watch_only",
                    "candidate_core_probability": 0.000348,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.365,
                    "candidate_market_no_price": 0.635,
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
                heating_path="building",
            )
        ],
        decision_rows=[
            decision_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-15",
                brain_verdict="brain_uncertain",
                source_trust="low_or_watch_weather_trust",
            )
        ],
        source_drilldown_rows=[
            {
                "icao": "KATL",
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "runtime_repair_next_action": "keep conditional until source truth sample grows",
            }
        ],
        city_timing_rows=[
            {
                "icao": "KATL",
                "local_time": "2026-06-15T06:30:00-04:00",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "KATL",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep conditional until source truth sample grows",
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
    assert row["preflip_candidate_core_probability"] == 0.000348
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_market_verdict"] == "core_probability_too_low"
    assert row["preflip_candidate_market_yes_price"] == 0.365
    assert row["preflip_candidate_market_no_price"] == 0.635
    assert row["post_timing_primary_blocker_class"] == "core_probability_fragile_review_after_window"
    assert row["post_timing_secondary_blockers"] == [
        "strategy_core_not_ready",
        "fragile_weather_context",
        "missing_candidate_bucket",
        "core_probability_too_low",
    ]


def test_strategy_above_candidate_uses_candidate_market_signal_when_alignment_quote_is_empty(
    tmp_path: Path,
) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=16,
                strategy_price=None,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                primary_bucket=13,
                candidate_next_bucket=14,
                candidate_bucket_source="runner_next",
                candidate_bucket_link_status="strategy_above_candidate",
                strategy_alignment_bucket=16,
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                candidate_bucket_market_comparison={
                    "candidate_core_bucket_posture": "broad_or_uncertain",
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_core_probability": 0.208917,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.43,
                    "candidate_market_no_price": 0.57,
                    "market_compare_status": "market_watching_candidate",
                },
                strategy_alignment_market_comparison={
                    "candidate_core_bucket_posture": None,
                    "candidate_core_confidence": None,
                    "candidate_core_probability": None,
                    "candidate_probability_method": None,
                    "candidate_market_verdict": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "market_compare_status": "candidate_not_quoted",
                },
            )
        ],
        decision_rows=[
            decision_row(
                icao="SAEZ",
                city="Buenos Aires",
                local_date="2026-06-15",
                brain_verdict="brain_uncertain",
                source_trust="medium_weather_trust",
            )
        ],
        source_drilldown_rows=[
            {
                "icao": "SAEZ",
                "current_flow_block_type": "bootstrap_or_watch",
                "resolution_class": "source_preference_review_ready",
                "runtime_repair_next_action": "keep conditional until source truth sample grows",
            }
        ],
        city_timing_rows=[
            {
                "icao": "SAEZ",
                "local_time": "2026-06-15T12:30:00-03:00",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": False,
            }
        ],
        telegram_blocker_rows=[
            {
                "icao": "SAEZ",
                "local_date": "2026-06-15",
                "strategy": "pre_peak_stall_upper_NO",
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

    row = payload["rows"][0]
    assert row["preflip_candidate_core_probability"] == 0.208917
    assert row["preflip_candidate_probability_method"] == "herbie_probability_surface"
    assert row["preflip_candidate_market_verdict"] == "core_probability_too_low"
    assert row["preflip_candidate_market_yes_price"] == 0.43
    assert row["preflip_candidate_market_no_price"] == 0.57
    assert row["telegram_blockers"] == [
        "strategy_core_not_ready",
        "core_market_not_confirming_strategy",
        "core_probability_too_low",
    ]
