from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import (
    alignment_row,
    build,
    decision_row,
    preflip_row,
    truth_row,
)


def test_watch_only_brain_uncertain_is_brain_diagnostic_not_other(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="EFHK",
                city="Helsinki",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=19,
                strategy_price=0.25,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_watch_only_brain_uncertain"
    assert row["diagnostic_blocker_class"] == "brain"
    assert row["diagnostic_blocker_subclass"] == "watch_only_brain_uncertain:runner_visible_but_brain_uncertain"
    assert row["diagnostic_blocker_reason_group"] == "watch_only_brain_uncertain"


def test_preheat_source_repair_is_timing_primary_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=74,
                strategy_price=None,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                strategy_blockers=["source_repair_required"],
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=74,
                candidate_next_bucket=None,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["source_repair_required"]},
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "timing_too_early_preheat:cancelled"


def test_stale_alignment_source_repair_uses_current_decision_as_timing_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="ZBAA",
                city="Beijing",
                local_date="2026-06-09",
                strategy="confirmed_bucket_lag",
                side="YES",
                strategy_bucket=28,
                strategy_price=0.34,
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
                alignment_reason="source_repair_required",
                gap_priority="P1",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="ZBAA",
                local_date="2026-06-09",
                primary_bucket=28,
                candidate_next_bucket=28,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["late_context"]},
            )
        ],
        decision_rows=[
            decision_row(
                icao="ZBAA",
                city="Beijing",
                local_date="2026-06-09",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["current_brain_verdict"] == "brain_late_context"
    assert row["current_source_trust"] == "late_context_only"
    assert row["decision_snapshot_mismatch"] is True
    assert row["current_decision_repair_cleared"] is True
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "late_context_core_blocked"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_core_market_not_confirming_strategy_can_enter_soft_paper_for_early_no(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.03,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["base_paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "core_market_not_confirming_strategy_paper_soft"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["diagnostic_blocker_class"] == "passed"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_cheap_early_no_can_enter_soft_paper_without_core_market_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.03,
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["too_early_preheat"]},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_market_yes_price": 0.02,
                    "candidate_core_probability": 0.14,
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="building",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "cheap_early_no_paper_soft_bridge"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert payload["summary"]["paper_soft_supported_rows"] == 1


def test_missing_strategy_price_can_use_preflip_market_no_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_market_no_price": 0.97,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.97
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"


def test_missing_strategy_price_can_derive_no_price_from_preflip_yes_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                primary_bucket=70,
                candidate_next_bucket=70,
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_market_yes_price": 0.03,
                    "candidate_core_probability": 0.21,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
                weather_trust_verdict="supports_early_heating_path",
                heating_path="accelerating",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.97
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no_from_yes_complement"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"


def test_city_preflip_context_sets_timing_without_using_mismatched_bucket_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="ZHHH",
                city="Wuhan",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=30,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="ZHHH",
                local_date="2026-06-09",
                primary_bucket=28,
                candidate_next_bucket=28,
                entry_timing_state="late_hold",
                market_comparison={
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_no_price": 0.88,
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_timing_label"] == "late_hold"
    assert row["entry_price_raw"] is None
    assert row["entry_price_defaulted"] is True
    assert row["entry_price_source"] == "default_entry_price"


def test_city_preflip_cancelled_no_candidate_bucket_blocks_supported_gate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="FACT",
                city="Cape Town",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=18,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="FACT",
                local_date="2026-06-09",
                primary_bucket=18,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["no_strategy_bucket_alignment"]},
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "cancelled"
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment"
    assert row["preflip_bucket_used_for_link"] == 18
    assert row["preflip_bucket_used_source"] == "primary_fallback"
    assert row["preflip_bucket_link_status"] == "primary_fallback_aligned"
    assert row["entry_price_raw"] is None
    assert row["entry_price_source"] == "default_entry_price"


def test_cancelled_no_strategy_and_core_market_reason_group_is_explicit(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LLBG",
                city="Tel Aviv",
                local_date="2026-06-09",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=32,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LLBG",
                local_date="2026-06-09",
                primary_bucket=30,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={
                    "status": "cancelled",
                    "reasons": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
                },
                market_comparison={"market_compare_status": "no_candidate_bucket"},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"
    assert row["diagnostic_blocker_reason_group"] == "no_strategy_bucket_alignment_and_core_market_not_confirming"
    assert row["preflip_bucket_used_source"] == "primary_fallback"
    assert row["preflip_bucket_link_status"] == "primary_fallback_mismatch"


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


def test_strategy_without_bucket_is_brain_not_price_even_in_entry_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KBKF",
                city="Denver",
                local_date="2026-06-09",
                strategy="printed_bucket_market_lag_v2",
                side="YES",
                strategy_bucket=None,
                strategy_price=None,
                weather_brain_gate="strategy_without_bucket",
                brain_verdict="brain_uncertain",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                local_date="2026-06-09",
                primary_bucket=88,
                candidate_next_bucket=89,
                entry_timing_state="entry_window",
                signal_state={"status": "active", "reasons": ["model_strategy_core_agree"]},
                market_comparison={
                    "candidate_market_yes_price": 0.225,
                    "candidate_market_no_price": 0.775,
                    "candidate_core_probability": 0.243735,
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_defaulted"] is True
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["diagnostic_blocker_class"] == "bucket_alignment"
    assert row["diagnostic_blocker_subclass"] == "strategy_without_bucket"
    assert row["diagnostic_blocker_reason_group"] == "strategy_without_bucket"


def test_bucket_hold_watch_does_not_open_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_watch",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["base_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_watch"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_bucket_hold_late_timing_stays_blocked_in_paper_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="late_hold",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["base_paper_permission"] == "paper_blocked_by_weather_brain"
    assert row["preflip_signal_status"] == "active"
    assert row["preflip_alert_status"] == "bucket_hold_strong"
    assert row["paper_timing_label"] == "late_hold"
    assert payload["summary"]["paper_supported_rows"] == 0


def test_city_quarantine_overrides_supported_permission(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=31,
                weather_brain_gate="profile_supports_upper_no_caution",
            )
        ],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"
    assert payload["summary"]["paper_supported_rows"] == 0
    assert payload["summary"]["policy_overrides"]["city_quarantine:HKO"] == 1


def test_city_quarantine_takes_precedence_over_strategy_shadow_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[alignment_row(icao="EDDM", city="Munich")],
        truth_rows=[],
    )

    row = payload["rows"][0]
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:EDDM"


def test_city_quarantine_still_applies_to_bucket_hold_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="HKO",
                city="Hong Kong",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=32,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="HKO",
                primary_bucket=32,
                candidate_next_bucket=32,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            )
        ],
    )

    row = payload["rows"][0]
    assert row["base_paper_permission"] == "paper_sim_weather_supported"
    assert row["paper_permission"] == "paper_review_only_city_quarantine"
    assert row["operational_policy_reason"] == "city_quarantine:HKO"


def test_truth_lookup_prefers_matching_local_date_before_latest_icao_snapshot(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-04", truth_bucket=82, detected_at_utc="2026-06-05T00:00:00+00:00"),
            truth_row(local_date="2026-06-05", truth_bucket=83, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] == 82
    assert row["paper_outcome"] == "paper_win"


def test_truth_lookup_does_not_close_with_other_local_date(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                local_date="2026-06-04",
                strategy="confirmed_bucket_lag",
                strategy_bucket=82,
            )
        ],
        truth_rows=[
            truth_row(local_date="2026-06-05", truth_bucket=82, detected_at_utc="2026-06-06T00:00:00+00:00"),
        ],
    )

    row = payload["rows"][0]
    assert row["truth_bucket"] is None
    assert row["paper_outcome"] == "paper_pending_truth"
    assert row["paper_pnl_usd"] is None


def test_preflip_lookup_prefers_matching_local_date_before_city_fallback(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="LTFM",
                city="Istanbul",
                local_date="2026-06-04",
                weather_brain_gate="weather_brain_bucket_hold_supported",
                strategy_bucket=22,
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                local_date="2026-06-04",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="bucket_hold_strong",
                entry_timing_state="entry_window",
                telegram_alert_candidate=True,
                signal_state={"status": "active", "reasons": ["model_holds_primary_bucket"]},
            ),
            preflip_row(
                icao="LTFM",
                local_date="2026-06-05",
                primary_bucket=22,
                candidate_next_bucket=22,
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["market_already_moved"]},
            ),
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_signal_status"] == "active"
    assert row["paper_permission"] == "paper_sim_weather_supported"


def test_lineage_classifies_non_trade_missing_strategy_bucket_as_diagnostic() -> None:
    summary = sim.lineage_summary(
        [
            {
                "icao": "EDDM",
                "local_date": "2026-06-10",
                "strategy": "thermal_observation",
                "side": "WAIT",
                "strategy_bucket": None,
                "paper_case_history_key": "EDDM|2026-06-10|thermal_observation|WAIT|",
                "preflip_bucket_used_source": "primary_fallback",
                "preflip_bucket_link_status": "missing_strategy_bucket",
                "candidate_bucket_source": "primary_fallback",
                "truth_source": None,
            },
            {
                "icao": "KBKF",
                "local_date": "2026-06-10",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": None,
                "paper_case_history_key": "KBKF|2026-06-10|printed_bucket_market_lag_v2|YES|",
                "preflip_bucket_used_source": "runner_next",
                "preflip_bucket_link_status": "candidate_aligned",
                "candidate_bucket_source": "runner_next",
                "truth_source": None,
            },
        ],
        run_today=date(2026, 6, 10),
    )

    assert summary["missing_strategy_bucket_by_class"] == {
        "strategy_bucket_missing_non_trade_diagnostic": 1,
        "strategy_bucket_missing_trade_gap": 1,
    }
    assert summary["joinable_rows"] == 1
    assert summary["unjoinable_rows"] == 1


def test_strategy_bucket_for_diagnostic_recovers_trade_bucket_from_preflip_link() -> None:
    bucket, source = sim.strategy_bucket_for_diagnostic(
        {"strategy_bucket": None},
        side="YES",
        preflip_link={
            "preflip_bucket_used_for_link": 90,
            "preflip_bucket_link_status": "candidate_aligned",
        },
    )

    assert bucket == 90
    assert source == "recovered_from_preflip:candidate_aligned"
