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
    assert payload["summary"]["by_underlying_repair_class"] == {
        "brain_active_current_confirmation": 1,
        "brain_shadow_historical_or_timing": 1,
    }
    assert payload["summary"]["by_effective_flow_blocker_class"] == {"brain": 1, "timing": 1}
    assert any(
        item["repair_class"] == "underlying_diagnostic:brain_active_current_confirmation"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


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
