from __future__ import annotations

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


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
    assert not any(item["repair_class"] == "timing:preheat_wait" for item in summary["strict_flow_repair_worklist"])


def test_current_filter_counts_exclude_historical_local_date_rows(tmp_path: Path) -> None:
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
            ),
            paper_row(
                icao="KATL",
                city="Atlanta",
                local_date="2026-06-09",
                paper_permission="paper_blocked_after_fact_market_moved",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_after_fact_market_moved",
                diagnostic_blocker_reason_group="after_fact_market_already_moved",
                paper_timing_label="late_hold",
            ),
        ],
        city_timing_rows=[
            {
                "icao": "CYYZ",
                "local_time": "2026-06-09T12:46:58-04:00",
                "timing_status": "sniper_window_watch",
                "recommended_action": "local_window_open_need_core_confirmation",
                "tg_timing_allowed": False,
            },
            {
                "icao": "KATL",
                "local_time": "2026-06-09T16:00:00-04:00",
                "timing_status": "late_watch_only",
                "recommended_action": "late_watch_only_no_tg",
                "tg_timing_allowed": False,
            },
        ],
    )

    assert payload["historical_local_date_rows"] == 1
    assert payload["current_filter_rows"] == 1
    assert payload["current_filter_diagnostic_class_counts"] == {"timing": 1}
    assert payload["current_filter_effective_flow_blocker_class_counts"] == {"timing": 1}
    assert payload["summary"]["by_diagnostic_blocker_class"] == {"brain": 1, "timing": 1}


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


def test_strict_row_exposes_current_city_timing_facts(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="KATL", city="Atlanta", paper_timing_label="watch_only")],
        city_timing_rows=[
            {
                "icao": "KATL",
                "local_time": "2026-06-08T12:00:00-04:00",
                "local_hour": 12.0,
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
                "paper_watch_allowed": True,
                "minutes_until_entry_open": 30,
                "minutes_until_entry_close": 390,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["city_timing_status"] == "preheat_wait"
    assert row["timing_allowed_now"] is False
    assert row["entry_window_open_now"] is False
    assert row["post_close_block"] is False
    assert row["preheat_wait"] is True
    assert row["city_timing_paper_watch_allowed"] is True
    assert row["local_hour"] == 12.0
    assert row["minutes_until_entry_open"] == 30
    assert row["minutes_until_entry_close"] == 390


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
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {"after_fact_market_moved": 1}
    assert summary["timing_allowed_core_confirmation_by_repair_class"] == {
        "after_fact_market_moved_review_only": 1
    }
    assert summary["timing_allowed_core_confirmation_by_gap"] == {"after_fact_market_moved": 1}
