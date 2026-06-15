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

def test_source_advisory_blocks_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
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
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is False
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_gate_relevant_conflict"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" in row["blockers"]
    assert payload["summary"]["by_source_diagnostic_class"] == {"source_advisory_conflict": 1}
    assert payload["summary"]["by_source_repair_class"] == {"source_gate_relevant_conflict": 1}
    assert any(
        item["repair_class"] == "source_diagnostic:source_gate_relevant_conflict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_source_advisory_shadow_is_not_reported_as_gate_relevant_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                paper_permission="paper_sim_weather_supported_soft",
                paper_timing_label="late_hold",
            )
        ],
        source_rows=[
            {
                "icao": "NZWN",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" not in row["blockers"]
    assert payload["summary"]["by_source_repair_class"] == {"source_advisory_shadow": 1}
    assert any(
        item["repair_class"] == "source_diagnostic:source_advisory_shadow"
        and item["priority"] == "P3"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "source_diagnostic:source_gate_relevant_conflict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert not any(
        item["repair_class"] == "underlying_diagnostic:source"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_source_repair_required_shadow_does_not_raise_underlying_source_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="OEJN",
                city="Jeddah",
                paper_permission="paper_blocked_by_weather_brain",
                paper_timing_label="late_hold",
                diagnostic_blocker_class="source",
                diagnostic_blocker_subclass="source_block_or_repair_required",
                diagnostic_blocker_reason_group="source_block_or_repair_required",
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
            )
        ],
        source_rows=[
            {
                "icao": "OEJN",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "source_repair_required",
                "issues": "source_conflict",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "OEJN",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            }
        ],
        city_timing_rows=[
            {
                "icao": "OEJN",
                "timing_status": "late_watch_only",
                "recommended_action": "late_watch_only_no_tg",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_repair_class"] == "source_repair_required_shadow"
    assert row["effective_flow_blocker_class"] == "timing"
    assert row["underlying_repair_class"] == "source_shadow_historical_or_timing"
    assert payload["summary"]["by_underlying_repair_class"] == {
        "source_shadow_historical_or_timing": 1
    }
    assert not any(
        item["repair_class"] == "underlying_diagnostic:source"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )
    assert any(
        item["repair_class"] == "source_diagnostic:source_repair_required_shadow"
        and item["priority"] == "P3"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_timing_allowed_source_advisory_shadow_does_not_mask_core_gate_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                diagnostic_blocker_class="core_market",
                diagnostic_blocker_subclass="core_market_not_confirming_strategy",
                diagnostic_blocker_reason_group="core_market_not_confirming_strategy",
                weather_brain_gate="strategy_contradicts_weather_brain",
            )
        ],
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
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["timing_allowed_failure_class"] == "brain_gate_not_allowed"
    assert "source_shadow:source_advisory_conflict" in row["timing_allowed_failure_factors"]
    assert row["timing_allowed_core_repair_class"] == "brain_gate_repair_needed"
    assert not any(
        item["repair_class"] == "timing_window_no_strict_candidate:source_not_clean_for_strict"
        for item in payload["summary"]["strict_flow_repair_worklist"]
    )


def test_timing_allowed_fragile_low_core_bridge_stays_review_only_not_raw_core_low(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="SBGR",
                city="Sao Paulo",
                paper_permission="paper_blocked_by_signal_state",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                weather_brain_gate="runner_visible_but_brain_uncertain",
                brain_verdict="brain_uncertain",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_waiting_near_peak_confirmation",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                strategy_bucket=22,
                entry_price=0.996,
                entry_price_raw=0.996,
                entry_price_defaulted=False,
                paper_timing_label="entry_window",
            )
        ],
        source_rows=[
            {
                "icao": "SBGR",
                "conflict_class": "advisory_taf_mapping_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "taf_conflict_advisory",
                "source_flags": "taf_conflict",
            }
        ],
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                local_date="2026-06-08",
                candidate_next_bucket=22,
                primary_bucket=21,
                strategy_alignment_bucket=22,
                market_comparison={
                    "candidate_market_yes_price": 0.004,
                    "candidate_market_no_price": 0.996,
                    "candidate_core_probability": 0.243735,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_watching_candidate",
                },
            )
        ],
        city_timing_rows=[
            {
                "icao": "SBGR",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            }
        ],
        city_timing_summary={"currently_tg_timing_allowed_icaos": ["SBGR"]},
        telegram_blocker_rows=[
            {
                "icao": "SBGR",
                "local_date": "2026-06-08",
                "strategy": "pre_peak_stall_upper_NO",
                "row_state": "observe_blocked",
                "primary_next_action": "keep fragile heating/weather rows in review until truth/evidence confirms them",
                "blockers": [
                    {"blocker": "fallback_probability_surface"},
                    {"blocker": "fragile_weather_context"},
                ],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_repair_class"] == "source_advisory_shadow"
    assert row["telegram_fragile_weather_context"] is True
    assert row["timing_allowed_failure_class"] == "fragile_weather_context_review_only"
    assert "fragile_weather_context" in row["timing_allowed_failure_factors"]
    assert "market:core_probability_too_low" in row["timing_allowed_failure_factors"]
    assert "source_shadow:source_advisory_conflict" in row["timing_allowed_failure_factors"]
    assert row["timing_allowed_next_repair"] == "keep fragile low-core row review-only until weather/core confirmation strengthens; do not weaken TG gate"
    assert row["timing_allowed_core_repair_class"] == "fragile_weather_context_review_only"
    assert row["timing_allowed_core_confirmation_gap"] == "fragile_weather_context_low_core_bridge"
    assert row["timing_allowed_core_repair_next_action"] == "keep row review-only until fragile weather/core context strengthens; do not weaken TG strictness"
    assert payload["summary"]["timing_allowed_non_candidate_by_failure_class"] == {
        "fragile_weather_context_review_only": 1
    }
    assert payload["summary"]["timing_allowed_core_confirmation_by_repair_class"] == {
        "fragile_weather_context_review_only": 1
    }
    assert payload["summary"]["timing_allowed_core_confirmation_by_gap"] == {
        "fragile_weather_context_low_core_bridge": 1
    }


def test_current_decision_source_repair_keeps_hard_source_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="ZBAA", city="Beijing")],
        source_rows=[
            {
                "icao": "ZBAA",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "source_conflict",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "ZBAA",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_repair_required"
    assert "source_not_clean_for_strict_signal:source_repair_required" in row["blockers"]
    assert "current_decision_source_repair_required" in row["blockers"]


def test_current_decision_non_repair_downgrades_stale_hard_source_diagnostic(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="EGLC", city="London")],
        source_rows=[
            {
                "icao": "EGLC",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "source_repair_required",
                "issues": "source_conflict",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "EGLC",
                "brain_verdict": "brain_weather_watch",
                "source_trust": "medium_weather_trust",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert "source_not_clean_for_strict_signal:source_advisory_conflict" in row["blockers"]
    assert "current_decision_source_repair_required" not in row["blockers"]


def test_source_reliability_non_hard_replay_downgrades_stale_hard_source_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="KLAX",
                city="Los Angeles",
                paper_permission="paper_blocked_by_signal_state",
                paper_timing_label="too_early_preheat",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                weather_brain_gate="blocked_by_weather_brain_repair",
                brain_verdict="brain_blocked_source",
            )
        ],
        source_rows=[
            {
                "icao": "KLAX",
                "conflict_class": "hard_source_conflict",
                "brain_gate_recommendation": "source_repair_required",
                "issues": "source_conflict|taf_missing",
                "source_flags": "taf_conflict|nowcast_conflict",
            }
        ],
        decision_rows=[
            {
                "icao": "KLAX",
                "brain_verdict": "brain_blocked_source",
                "source_trust": "source_repair_required",
            }
        ],
        city_timing_rows=[
            {
                "icao": "KLAX",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        source_reliability_rows=[
            {
                "icao": "KLAX",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "recommended_action": "restore or confirm missing TAF context before strong candidate promotion",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"


def test_source_reliability_source_context_replay_marks_clean_source_as_advisory(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="LEMD",
                city="Madrid",
                paper_permission="paper_blocked_by_signal_state",
                paper_timing_label="too_early_preheat",
                diagnostic_blocker_class="timing",
                diagnostic_blocker_subclass="timing_too_early_preheat:cancelled",
                diagnostic_blocker_reason_group="late_context_core_blocked",
                weather_brain_gate="strategy_contradicts_weather_brain",
                brain_verdict="brain_late_context",
            )
        ],
        source_rows=[
            {
                "icao": "LEMD",
                "conflict_class": "late_context_conflict_watch",
                "brain_gate_recommendation": "advisory_watch",
                "issues": "",
                "source_flags": "",
            }
        ],
        city_timing_rows=[
            {
                "icao": "LEMD",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            }
        ],
        source_reliability_rows=[
            {
                "icao": "LEMD",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "recommended_action": "resolve TAF and observed-source divergence against active bucket truth before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_diagnostic_class"] == "source_advisory_conflict"
    assert row["source_repair_class"] == "source_advisory_shadow"


def test_current_decision_blocks_stale_otherwise_strict_operator_watch_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [paper_row(icao="LLBG", city="Tel Aviv")],
        decision_rows=[
            {
                "icao": "LLBG",
                "brain_verdict": "brain_late_context",
                "source_trust": "late_context_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["current_brain_verdict"] == "brain_late_context"
    assert row["current_source_trust"] == "late_context_only"
    assert row["decision_snapshot_mismatch"] is True
    assert "current_decision_not_strict_ready:brain_late_context" in row["blockers"]
    assert payload["summary"]["decision_snapshot_mismatch_icaos"] == ["LLBG"]
    assert payload["summary"]["decision_snapshot_mismatch_status"] == "gate_relevant_mismatch"
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_icaos"] == ["LLBG"]
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_rows"] == 1


def test_non_strict_decision_snapshot_mismatch_is_non_actionable_summary_noise(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="ZBAA",
                city="Beijing",
                paper_permission="paper_watch_only_brain_uncertain",
                diagnostic_blocker_class="timing",
                brain_verdict="brain_blocked_source",
            )
        ],
        decision_rows=[
            {
                "icao": "ZBAA",
                "brain_verdict": "brain_late_context",
                "source_trust": "late_context_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["decision_snapshot_mismatch"] is True
    assert row["price_required_for_strict_watch"] is False
    assert payload["summary"]["decision_snapshot_mismatch_icaos"] == ["ZBAA"]
    assert payload["summary"]["decision_snapshot_mismatch_status"] == "non_actionable_rows_only"
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_icaos"] == []
    assert payload["summary"]["decision_snapshot_mismatch_gate_relevant_rows"] == 0


def test_daytime_warsaw_operator_watch_candidate_can_pass(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            paper_row(
                icao="EPWA",
                city="Warsaw",
                strategy="pre_peak_stall_upper_NO",
                side="NO",
                strategy_bucket=25,
                entry_price=0.015,
                entry_price_raw=0.015,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["strict_paper_signal_candidate"] is True
    assert row["local_hour_at_signal"] == 14.0
    assert "late_local_time_for_tg_watch" not in row["blockers"]


def test_evening_warsaw_operator_watch_candidate_is_blocked(tmp_path: Path) -> None:
    paper = tmp_path / "paper.json"
    write_json(
        paper,
        {
            "rows": [
                paper_row(
                    icao="EPWA",
                    city="Warsaw",
                    strategy="pre_peak_stall_upper_NO",
                    side="NO",
                    strategy_bucket=25,
                    entry_price=0.015,
                    entry_price_raw=0.015,
                )
            ]
        },
    )

    payload = board.build_payload(paper_json=paper, generated_at_utc="2026-06-08T17:09:00+00:00")

    row = payload["rows"][0]
    assert payload["summary"]["strict_paper_signal_candidates"] == 0
    assert row["strict_paper_signal_candidate"] is False
    assert row["local_hour_at_signal"] == 19.15
    assert "late_local_time_for_tg_watch" in row["blockers"]
