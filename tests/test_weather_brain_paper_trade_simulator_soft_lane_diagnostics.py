from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_paper_trade_simulator_fixtures import alignment_row, build, decision_row, preflip_row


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


def test_brain_uncertain_watch_gate_does_not_get_soft_support(tmp_path: Path) -> None:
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
                brain_verdict="brain_uncertain",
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
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_soft_reason"] is None
    assert payload["summary"]["paper_soft_supported_rows"] == 0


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


def test_candidate_bucket_market_context_can_supply_price_for_aligned_strategy_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="SBGR",
                city="Sao Paulo",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=22,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-13",
                primary_bucket=21,
                candidate_next_bucket=22,
                strategy_alignment_bucket=22,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                },
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_no_price": 0.585,
                    "candidate_core_probability": 0.195256,
                    "candidate_market_verdict": "core_context_only",
                },
                strategy_alignment_market_comparison={
                    "market_compare_status": "market_watching_candidate",
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_no_price": 0.585,
                    "candidate_core_probability": 0.195256,
                    "candidate_market_verdict": "core_context_only",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_bucket_link_status"] == "candidate_aligned"
    assert row["entry_price_raw"] == 0.585
    assert row["entry_price_defaulted"] is False
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_sim_weather_supported_soft"
    assert row["paper_soft_reason"] == "watch_only_uncertain_gate:runner_visible_but_brain_uncertain"


def test_primary_fallback_mismatch_with_strategy_price_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KLGA",
                city="New York",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=70,
                strategy_price=0.012,
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KLGA",
                local_date="2026-06-13",
                primary_bucket=69,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_mismatch",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_market_yes_price": None,
                    "candidate_market_no_price": None,
                    "candidate_core_probability": None,
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.012
    assert row["entry_price_source"] == "strategy_price"
    assert row["preflip_bucket_link_status"] == "primary_fallback_mismatch"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"


def test_extreme_no_price_blocks_late_context_soft_no_as_after_fact(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=20,
                strategy_price=None,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                primary_bucket=19,
                candidate_next_bucket=20,
                strategy_alignment_bucket=20,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215653,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.0005,
                    "candidate_market_no_price": 0.9995,
                    "candidate_core_probability": 0.215653,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="CYYZ",
                city="Toronto",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["entry_price_raw"] == 0.9995
    assert row["entry_price_source"] == "preflip_market_no"
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"


def test_late_hold_runner_visible_no_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=38,
                strategy_price=0.03,
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                primary_bucket=36,
                candidate_next_bucket=38,
                strategy_alignment_bucket=38,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.28,
                    "candidate_market_no_price": 0.72,
                    "candidate_core_probability": 0.081431,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="OEJN",
                city="Jeddah",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "late_hold"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_late_hold:cancelled"


def test_late_hold_primary_visible_no_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=27,
                strategy_price=0.01,
                weather_brain_gate="primary_visible_but_brain_uncertain",
                brain_verdict="brain_late_context",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                primary_bucket=27,
                candidate_next_bucket=None,
                candidate_bucket_source="missing_candidate",
                candidate_bucket_link_status="primary_fallback_aligned",
                alert_status="observe_only",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["core_market_not_confirming_strategy"]},
                market_comparison={
                    "candidate_market_yes_price": 0.998,
                    "candidate_market_no_price": 0.002,
                    "candidate_core_probability": 0.496988,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="RJTT",
                city="Tokyo",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "late_hold"
    assert row["paper_permission"] == "paper_blocked_after_fact_market_moved"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_after_fact_market_moved"


def test_lesson_only_strategy_decision_does_not_enter_soft_lane(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        alignment_rows=[
            alignment_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=90,
                strategy_price=None,
                weather_brain_gate="profile_supports_upper_no_caution",
                brain_verdict="brain_late_context",
                strategy_decision="lesson_only",
                strategy_reason="local timing/heating path is late or spent; keep closeout evidence only",
            )
        ],
        truth_rows=[],
        preflip_rows=[
            preflip_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                primary_bucket=81,
                candidate_next_bucket=90,
                strategy_alignment_bucket=90,
                candidate_bucket_source="directional_strategy_bucket",
                candidate_bucket_link_status="candidate_aligned",
                alert_status="observe_only",
                entry_timing_state="too_early_preheat",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_late_context", "core_not_bucket_hold_ready:core_blocked_late"]},
                strategy_alignment_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.000019,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                candidate_bucket_market_comparison={
                    "candidate_market_yes_price": 0.505,
                    "candidate_market_no_price": 0.495,
                    "candidate_core_probability": 0.000019,
                    "candidate_market_verdict": "core_context_only",
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
                heating_path="peak_locked",
            )
        ],
        decision_rows=[
            decision_row(
                icao="KMIA",
                city="Miami",
                local_date="2026-06-13",
                brain_verdict="brain_late_context",
                source_trust="late_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["paper_timing_label"] == "too_early_preheat"
    assert row["paper_permission"] == "paper_blocked_by_signal_state"
    assert row["paper_soft_reason"] is None
    assert row["diagnostic_blocker_class"] == "timing"
    assert row["diagnostic_blocker_subclass"] == "timing_too_early_preheat:cancelled"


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
