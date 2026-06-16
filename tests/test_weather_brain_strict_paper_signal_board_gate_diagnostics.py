from __future__ import annotations

import sys
from pathlib import Path

from scripts.weather_brain_strict_flow_repair_worklist import strict_flow_repair_worklist

sys.path.append(str(Path(__file__).resolve().parent))

from weather_brain_strict_paper_signal_board_fixtures import build, paper_row, preflip_row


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
    assert not any(item["repair_class"] == "active_effective_flow:core_market" for item in worklist)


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
    assert summary["timing_allowed_non_candidate_by_failure_class"] == {"paper_permission_not_strict": 1}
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
